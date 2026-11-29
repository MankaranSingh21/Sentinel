"""The conflict engine's core behaviour, in pixel mode.

These tests are the ones that distinguish a conflict detector from a
proximity alarm: what fires, what must never fire, and whether the
reported numbers are the numbers the method claims.
"""

import pytest

from conftest import (CYCLIST, PEDESTRIAN, VEHICLE, Mover, box_at, detections,
                      empty_detections, run_frames, run_movers)
from src.near_miss import NearMissTracker

FPS = 30.0


def engine(**kwargs) -> NearMissTracker:
    defaults = dict(distance_threshold_px=80.0, ttc_threshold_seconds=1.5,
                    cooldown_frames=30, fps=FPS, history_len=15,
                    velocity_window=5)
    defaults.update(kwargs)
    return NearMissTracker(**defaults)


# ── a genuine conflict fires, with the arithmetic the method claims ─────
def test_head_on_approach_fires_exactly_once_at_the_first_qualifying_frame():
    # Vehicle at +4 px/frame, pedestrian at -2 px/frame on the same row:
    # the gap closes at 6 px/frame from 300 px, crossing the 80 px
    # threshold at frame 37 (gap 78 px).
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=41)

    assert len(events) == 1
    assert events[0].frame_idx == 37
    assert events[0].distance_px == pytest.approx(78.0)


def test_ttc_equals_distance_over_closing_speed_over_fps():
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=41)

    ev = events[0]
    assert ev.closing_speed_px_per_frame == pytest.approx(6.0)
    assert ev.ttc_seconds == pytest.approx(
        ev.distance_px / ev.closing_speed_px_per_frame / FPS)
    assert ev.ttc_seconds == pytest.approx(78.0 / 6.0 / 30.0)


def test_event_carries_the_pair_identity_and_both_positions():
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(7, PEDESTRIAN, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=41)

    ev = events[0]
    assert (ev.vehicle_id, ev.vru_id, ev.vru_category) == (1, 7, "pedestrian")
    assert ev.vehicle_centroid == pytest.approx((148.0, 300.0))
    assert ev.vru_centroid == pytest.approx((226.0, 300.0))
    assert ev.timestamp == pytest.approx(37 / FPS)


def test_explicit_timestamp_overrides_the_frame_index_derived_one():
    tracker = engine()
    events = []
    for f in range(41):
        frame = [
            (1, VEHICLE, box_at(4.0 * f, 300.0)),
            (2, PEDESTRIAN, box_at(300.0 - 2.0 * f, 300.0)),
        ]
        events.extend(tracker.update(detections(frame), frame_idx=f,
                                     timestamp=100.0 + f))
    assert events[0].timestamp == pytest.approx(137.0)


@pytest.mark.parametrize("vru_class,expected", [(PEDESTRIAN, "pedestrian"),
                                                (CYCLIST, "cyclist")])
def test_both_vru_categories_are_assessed_against_vehicles(vru_class, expected):
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, vru_class, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=41)

    assert len(events) == 1
    assert events[0].vru_category == expected


# ── what must never fire ────────────────────────────────────────────────
@pytest.mark.parametrize("separation_px", [20.0, 50.0, 79.0])
def test_parallel_tracks_at_constant_separation_never_fire(separation_px):
    # THE property that makes this more than a proximity alarm. A car
    # travelling alongside a pedestrian has a large *relative* speed to
    # the scene but zero closing speed, so there is no conflict however
    # close it passes. Pixel distance alone would flag every frame here.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (100.0, 300.0), (9.0, 0.0)),
        Mover(2, PEDESTRIAN, (100.0, 300.0 + separation_px), (9.0, 0.0)),
    ], n_frames=60)

    assert events == []
    assert tracker.rejections["separating"] > 0
    assert tracker.rejections["too_far"] == 0   # distance was never the filter


def test_separating_pair_never_fires():
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (150.0, 300.0), (-3.0, 0.0)),
        Mover(2, PEDESTRIAN, (200.0, 300.0), (3.0, 0.0)),
    ], n_frames=40)

    assert events == []
    assert tracker.rejections["separating"] > 0


def test_pair_inside_distance_threshold_but_above_ttc_threshold_does_not_fire():
    # 70 px apart — well inside the 80 px threshold — but drifting together
    # at only 0.25 px/frame, so TTC is 9.3 s. Distance proximity on its own
    # is not a conflict.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (0.0, 0.0)),
        Mover(2, PEDESTRIAN, (70.0, 300.0), (-0.25, 0.0)),
    ], n_frames=20)

    assert events == []
    assert tracker.rejections["ttc_above_threshold"] > 0


@pytest.mark.parametrize("class_a,class_b", [
    (PEDESTRIAN, PEDESTRIAN),
    (PEDESTRIAN, CYCLIST),
    (CYCLIST, CYCLIST),
    (VEHICLE, VEHICLE),
])
def test_non_vehicle_vru_pairs_are_never_conflicts(class_a, class_b):
    # Only vehicle <-> VRU encounters are conflicts. Two pedestrians
    # brushing past each other is not a road-safety event, and two cars
    # are outside this system's scope.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, class_a, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, class_b, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=60)

    assert events == []


def test_vanished_track_is_not_flagged_from_its_stale_last_position():
    # The pedestrian is dropped at frame 110 while still 82 px away. The
    # vehicle keeps closing, so the pedestrian's *remembered* centroid
    # would be well inside threshold with a 1.2 s TTC — a phantom
    # encounter. Only tracks seen in the current frame may be paired.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (2.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (0.0, 0.0), last_frame=109),
    ], n_frames=126)

    assert events == []


def test_the_same_scenario_does_fire_while_the_track_is_still_present():
    # Control for the test above: the geometry is a real conflict, so the
    # absence of events there is caused by the track vanishing, not by the
    # scenario being benign.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (2.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (0.0, 0.0)),
    ], n_frames=126)

    assert len(events) >= 1
    assert events[0].frame_idx == 110


def test_empty_frames_produce_no_events_and_do_not_raise():
    tracker = engine()
    for f in range(10):
        assert tracker.update(empty_detections(), frame_idx=f) == []


def test_a_lone_vehicle_or_lone_vru_produces_no_events():
    tracker = engine()
    events = run_movers(tracker, [Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0))],
                        n_frames=40)
    assert events == []

    tracker = engine()
    events = run_movers(tracker, [Mover(2, PEDESTRIAN, (0.0, 300.0), (4.0, 0.0))],
                        n_frames=40)
    assert events == []


def test_unrecognised_class_ids_are_neither_vehicle_nor_vru():
    # A detector class outside the three the project maps must not be
    # silently treated as either side of a conflict.
    tracker = engine()
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, 99, (300.0, 300.0), (-2.0, 0.0)),
    ], n_frames=60)

    assert events == []


# ── cooldown ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cooldown", [5, 10, 30])
def test_cooldown_suppresses_repeats_and_spaces_events_by_exactly_cooldown_frames(cooldown):
    # The pair closes at 2 px/frame from 300 px, so it satisfies both
    # thresholds continuously from frame 110 onward. Without a cooldown
    # that is one event per frame; with one it is a single event per
    # encounter, re-armed every `cooldown_frames`.
    tracker = engine(cooldown_frames=cooldown)
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (1.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (-1.0, 0.0)),
    ], n_frames=146)

    frames = [e.frame_idx for e in events]
    assert frames[0] == 110
    assert len(frames) > 1
    assert all(b - a == cooldown for a, b in zip(frames, frames[1:]))
    assert tracker.rejections["cooldown"] > 0


def test_cooldown_is_per_pair_so_a_second_vru_is_not_muted_by_the_first():
    tracker = engine(cooldown_frames=30)
    events = run_movers(tracker, [
        Mover(1, VEHICLE, (0.0, 300.0), (4.0, 0.0)),
        Mover(2, PEDESTRIAN, (300.0, 300.0), (-2.0, 0.0)),
        Mover(3, CYCLIST, (300.0, 320.0), (-2.0, 0.0)),
    ], n_frames=41)

    assert {e.vru_id for e in events} == {2, 3}


def test_a_fresh_tracker_has_no_cooldown_state_and_an_empty_rejection_log():
    tracker = engine()
    assert tracker.rejections == {}
    assert tracker.metric is False


# ── velocity estimation ─────────────────────────────────────────────────
def test_smoothed_velocity_measures_over_the_window_not_two_frames():
    # A box that jitters +-5 px every frame but does not move: a two-frame
    # difference reads 10 px/frame, the smoothed estimate reads ~0. This is
    # why TTC is computed from the smoothed value.
    tracker = engine()
    frames = []
    for f in range(12):
        jitter = 5.0 if f % 2 else -5.0
        frames.append([(1, VEHICLE, box_at(100.0 + jitter, 300.0))])
    run_frames(tracker, frames)

    smoothed = tracker.smoothed_velocity(1)
    assert abs(float(smoothed[0])) <= 2.5
    assert abs(float(tracker.get_velocity(1)[0])) == pytest.approx(10.0)


def test_velocity_of_an_unseen_or_single_sighting_track_is_zero():
    tracker = engine()
    assert tracker.get_velocity(404).tolist() == [0.0, 0.0]
    tracker.update(detections([(1, VEHICLE, box_at(10.0, 10.0))]), frame_idx=0)
    assert tracker.smoothed_velocity(1).tolist() == [0.0, 0.0]
