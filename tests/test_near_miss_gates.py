"""The three optional false-positive gates.

For each gate: it must suppress the false-positive class it was written
for, it must leave a genuine conflict alone, and it must be off unless
asked for.
"""

import numpy as np
import pytest

from conftest import (CYCLIST, PEDESTRIAN, VEHICLE, Mover, box_on_ground,
                      run_frames, run_movers)
from src.density import Zone
from src.near_miss import NearMissTracker

FPS = 30.0


def engine(**kwargs) -> NearMissTracker:
    defaults = dict(distance_threshold_px=80.0, ttc_threshold_seconds=1.5,
                    cooldown_frames=30, fps=FPS, history_len=15,
                    velocity_window=5)
    defaults.update(kwargs)
    return NearMissTracker(**defaults)


def zone(name: str, x0: float, y0: float, x1: float, y1: float) -> Zone:
    return Zone(name=name,
                polygon=np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                                 dtype=np.int32))


# A pedestrian walking into the path of a *stationary* vehicle. The pair
# closes at 6 px/frame purely because the pedestrian moves.
def stationary_vehicle_scenario():
    return [Mover(1, VEHICLE, (0.0, 300.0), (0.0, 0.0)),
            Mover(2, PEDESTRIAN, (300.0, 300.0), (-6.0, 0.0))]


# The same encounter with the vehicle genuinely moving at 4 px/frame.
def moving_vehicle_scenario():
    return [Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
            Mover(2, PEDESTRIAN, (300.0, 300.0), (-2.0, 0.0))]


# ── GATE-01: min_vehicle_speed_px ───────────────────────────────────────
def test_stationary_vehicle_conflict_fires_when_the_gate_is_off():
    # Control: this is the queued-at-a-red-light false positive. Relative
    # velocity is real and TTC is finite, so the ungated engine flags it.
    events = run_movers(engine(), stationary_vehicle_scenario(), n_frames=41)
    assert len(events) == 1
    assert events[0].frame_idx == 37


def test_min_vehicle_speed_suppresses_a_pedestrian_passing_a_stopped_vehicle():
    tracker = engine(min_vehicle_speed_px=1.0)
    events = run_movers(tracker, stationary_vehicle_scenario(), n_frames=41)

    assert events == []
    assert tracker.rejections["vehicle_stationary"] > 0


def test_min_vehicle_speed_does_not_suppress_a_moving_vehicle():
    gated = engine(min_vehicle_speed_px=1.0)
    ungated = engine()
    assert ([(e.frame_idx, e.vehicle_id, e.vru_id)
             for e in run_movers(gated, moving_vehicle_scenario(), n_frames=41)]
            == [(e.frame_idx, e.vehicle_id, e.vru_id)
                for e in run_movers(ungated, moving_vehicle_scenario(), n_frames=41)])


def test_min_vehicle_speed_drops_a_vehicle_whose_speed_is_not_yet_measurable():
    # A track on its first frame has no velocity estimate, so a speed gate
    # necessarily treats it as stationary. Harmless (the encounter is
    # re-assessed every frame) but worth knowing: this gate costs one
    # frame of latency on every new vehicle track.
    tracker = engine(min_vehicle_speed_px=1.0)
    run_movers(tracker, moving_vehicle_scenario(), n_frames=1)
    assert tracker.rejections["vehicle_stationary"] == 1


@pytest.mark.parametrize("threshold,should_fire", [(3.9, True), (4.1, False)])
def test_min_vehicle_speed_threshold_brackets_the_vehicle_speed(threshold, should_fire):
    # The vehicle's smoothed speed is exactly 4 px/frame, so the gate must
    # pass it just below that and drop it just above.
    tracker = engine(min_vehicle_speed_px=threshold)
    events = run_movers(tracker, moving_vehicle_scenario(), n_frames=41)
    assert bool(events) is should_fire


# ── GATE-02: scope_zones ────────────────────────────────────────────────
def zone_scenario(ground_y: float = 600.0, box_h: float = 40.0):
    """A head-on conflict whose ground-contact points sit on `ground_y`."""
    frames = []
    for f in range(41):
        frames.append([
            (1, VEHICLE, box_on_ground(4.0 * f, ground_y, h=box_h)),
            (2, PEDESTRIAN, box_on_ground(300.0 - 2.0 * f, ground_y, h=box_h)),
        ])
    return frames


def test_scope_zones_passes_a_conflict_inside_the_zone():
    tracker = engine(scope_zones=[zone("junction", 0, 500, 500, 700)])
    events = run_frames(tracker, zone_scenario())

    assert len(events) == 1
    assert events[0].frame_idx == 37
    assert tracker.rejections["out_of_scope"] == 0


def test_scope_zones_suppresses_a_conflict_outside_every_zone():
    # Same geometry, zone somewhere else in the frame.
    tracker = engine(scope_zones=[zone("elsewhere", 800, 500, 1200, 700)])
    events = run_frames(tracker, zone_scenario())

    assert events == []
    assert tracker.rejections["out_of_scope"] > 0


def test_scope_zones_suppresses_a_pair_with_only_one_side_inside():
    # Assessment is pairwise, so a vehicle on calibrated ground paired
    # with a pedestrian outside it is still outside scope.
    tracker = engine(scope_zones=[zone("near_half", 0, 500, 200, 700)])
    events = run_frames(tracker, zone_scenario())

    assert events == []
    assert tracker.rejections["out_of_scope"] > 0


def test_scope_zones_tests_the_ground_contact_point_not_the_centroid():
    # 200 px-tall boxes standing on row 600: feet at 600, centroid at 500.
    # A zone band containing the feet admits the pair; a band containing
    # only the centroid does not. Zone membership is about where a track
    # stands on the road, not where its box middle happens to land.
    feet_zone = engine(scope_zones=[zone("feet", 0, 550, 500, 700)])
    centroid_zone = engine(scope_zones=[zone("centroid", 0, 450, 500, 550)])

    assert len(run_frames(feet_zone, zone_scenario(box_h=200.0))) == 1
    assert run_frames(centroid_zone, zone_scenario(box_h=200.0)) == []


def test_overlapping_scope_zones_do_not_double_suppress_or_double_fire():
    tracker = engine(scope_zones=[zone("a", 0, 500, 500, 700),
                                  zone("b", 100, 500, 600, 700)])
    assert len(run_frames(tracker, zone_scenario())) == 1


# ── GATE-03: require_approach ───────────────────────────────────────────
def jitter_scenario():
    """A conflict manufactured by inconsistent velocity smoothing.

    The pedestrian walks steadily right at 1 px/frame, then its box jumps
    6 px further right on the final frame (detector jitter). The vehicle
    track is only two frames old, so its velocity is measured over one
    frame while the pedestrian's is smoothed over four — which understates
    the pedestrian's retreat and leaves a positive projected closing
    speed even though the real gap just widened from 28 px to 29 px.
    """
    frames = []
    for f in range(20):
        ped_x = 100.0 + f if f < 19 else 124.0
        entries = [(2, PEDESTRIAN, box_on_ground(ped_x, 320.0))]
        if f >= 18:
            entries.append((1, VEHICLE, box_on_ground(90.0 + 5.0 * (f - 18), 320.0)))
        frames.append(entries)
    return frames


def test_jitter_driven_conflict_fires_when_require_approach_is_off():
    tracker = engine()
    events = run_frames(tracker, jitter_scenario())

    assert len(events) == 1
    assert events[0].frame_idx == 19
    assert events[0].closing_speed_px_per_frame > 0


def test_require_approach_suppresses_a_pair_whose_separation_grew():
    tracker = engine(require_approach=True)
    events = run_frames(tracker, jitter_scenario())

    assert events == []
    assert tracker.rejections["not_approaching"] > 0


def test_require_approach_does_not_suppress_a_steady_head_on_conflict():
    gated = engine(require_approach=True)
    events = run_movers(gated, moving_vehicle_scenario(), n_frames=41)

    assert len(events) == 1
    assert events[0].frame_idx == 37
    assert gated.rejections["not_approaching"] == 0


@pytest.mark.parametrize("scenario,n_frames", [
    (moving_vehicle_scenario(), 41),
    (stationary_vehicle_scenario(), 41),
    ([Mover(1, VEHICLE, (0.0, 300.0), (1.0, 0.0)),
      Mover(2, PEDESTRIAN, (300.0, 300.0), (-1.0, 0.0))], 146),
    ([Mover(1, VEHICLE, (0.0, 300.0), (3.0, 2.0)),
      Mover(2, CYCLIST, (400.0, 500.0), (-2.0, -3.0))], 80),
])
def test_require_approach_changes_nothing_for_tracks_of_equal_age(scenario, n_frames):
    # Non-obvious domain/maths fact worth pinning: when both tracks have
    # the same velocity window and no frame gaps, a positive projected
    # closing speed *implies* the separation shrank (Cauchy-Schwarz on
    # r_then . r_now > |r_now|^2), so this gate cannot reject anything the
    # engine would otherwise fire. It only bites when the two tracks are
    # smoothed over different baselines, as in jitter_scenario() above.
    # If this test starts failing, the velocity/approach windows have been
    # decoupled — which is a behaviour change, not a refactor.
    gated = run_movers(engine(require_approach=True), scenario, n_frames)
    ungated = run_movers(engine(), scenario, n_frames)
    assert ([(e.frame_idx, e.vehicle_id, e.vru_id) for e in gated]
            == [(e.frame_idx, e.vehicle_id, e.vru_id) for e in ungated])


# ── all three default to off ────────────────────────────────────────────
def test_gate_parameters_default_to_their_inactive_values():
    tracker = NearMissTracker()
    assert tracker.min_vehicle_speed_px == 0.0
    assert tracker.scope_zones == []
    assert tracker.require_approach is False


@pytest.mark.parametrize("scenario_name", ["stationary_vehicle", "jitter", "zoned"])
def test_default_construction_behaves_exactly_like_the_ungated_engine(scenario_name):
    # Every one of these would be suppressed by one of the gates, so if a
    # default ever flipped on, these counts would drop.
    explicit = engine(min_vehicle_speed_px=0.0, scope_zones=(),
                      require_approach=False)
    default = engine()

    if scenario_name == "stationary_vehicle":
        a = run_movers(explicit, stationary_vehicle_scenario(), 41)
        b = run_movers(default, stationary_vehicle_scenario(), 41)
    elif scenario_name == "jitter":
        a = run_frames(explicit, jitter_scenario())
        b = run_frames(default, jitter_scenario())
    else:
        a = run_frames(explicit, zone_scenario())
        b = run_frames(default, zone_scenario())

    assert len(a) == len(b) == 1
    for reason in ("vehicle_stationary", "out_of_scope", "not_approaching"):
        assert default.rejections[reason] == 0
