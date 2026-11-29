"""Metric mode: the conflict engine driven by a calibrated ground plane.

The point of metric mode is that a threshold means the same thing on
every camera, so these tests check that distances really are metres,
that the metric threshold replaces the pixel one rather than joining it,
and that the metric event fields are populated only when they are real.
"""

import pytest

from conftest import PEDESTRIAN, VEHICLE, box_on_ground, run_frames
from src.calibration import GroundPlane
from src.near_miss import NearMissTracker

FPS = 30.0

# A plane with round numbers so the expected metres are checkable by hand.
# At image row 900: (row - horizon) = 600, so lateral scale is
# 600 / 5 m = 120 px per metre and depth is 1000 * 5 / 600 = 8.33 m.
# At image row 320: (row - horizon) = 20, so only 4 px per metre.
PLANE = GroundPlane(
    horizon_y=300.0, camera_height_m=5.0, focal_px=1000.0, principal_x=640.0,
    frame_size=(1280, 1080), samples=120, distinct_tracks=18,
    height_fit_r2=0.92, speed_median_mps=1.35,
)

NEAR_ROW = 900.0    # 120 px per metre
FAR_ROW = 320.0     # 4 px per metre


def engine(**kwargs) -> NearMissTracker:
    defaults = dict(distance_threshold_px=80.0, ttc_threshold_seconds=1.5,
                    cooldown_frames=30, fps=FPS, history_len=15,
                    velocity_window=5)
    defaults.update(kwargs)
    return NearMissTracker(**defaults)


def lateral_approach(row: float, vehicle_x0: float, vehicle_vx: float,
                     ped_x: float, n_frames: int = 20):
    """Vehicle sliding laterally toward a stationary pedestrian, both
    standing on the same image row (so scale is constant along the path)."""
    return [[(1, VEHICLE, box_on_ground(vehicle_x0 + vehicle_vx * f, row)),
             (2, PEDESTRIAN, box_on_ground(ped_x, row))]
            for f in range(n_frames)]


# ── metres, not pixels ──────────────────────────────────────────────────
def test_metric_mode_reports_distance_in_metres():
    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    assert tracker.metric is True
    events = run_frames(tracker, lateral_approach(NEAR_ROW, 430.0, 6.0, 700.0))

    ev = events[0]
    # 264 px at 120 px/m = 2.2 m.
    assert ev.distance_m == pytest.approx(2.2, abs=1e-9)
    assert ev.distance_m == pytest.approx(
        PLANE.ground_distance((ev.vehicle_centroid[0], NEAR_ROW),
                              (ev.vru_centroid[0], NEAR_ROW)))
    assert ev.distance_px == pytest.approx(264.0)


def test_metric_mode_ttc_is_metric_distance_over_metric_closing_speed():
    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    events = run_frames(tracker, lateral_approach(NEAR_ROW, 430.0, 6.0, 700.0))

    ev = events[0]
    # 6 px/frame at 120 px/m is 0.05 m/frame, i.e. 1.5 m/s at 30 fps.
    assert ev.closing_speed_mps == pytest.approx(1.5)
    assert ev.ttc_seconds == pytest.approx(ev.distance_m / ev.closing_speed_mps)
    assert ev.ttc_seconds == pytest.approx(2.2 / 1.5)


def test_metric_mode_reports_the_vehicle_ground_speed():
    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    events = run_frames(tracker, lateral_approach(NEAR_ROW, 430.0, 6.0, 700.0))

    assert events[0].vehicle_speed_mps == pytest.approx(1.5)


def test_metric_mode_ignores_the_pixel_distance_threshold():
    # 264 px apart is more than three times the 80 px threshold, yet the
    # pair is 2.2 m apart on the ground. Near the camera, pixels massively
    # over-state separation — which is the whole reason for calibrating.
    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    events = run_frames(tracker, lateral_approach(NEAR_ROW, 430.0, 6.0, 700.0))

    assert events
    assert events[0].distance_px > tracker.distance_threshold_px


def test_metric_mode_rejects_a_pair_close_in_pixels_but_far_in_metres():
    # Far up the road 60 px is 15 m. Pixel mode flags it; metric mode
    # must not. This is the false-positive class metric thresholds exist
    # to remove.
    frames = lateral_approach(FAR_ROW, 600.0, 2.0, 660.0, n_frames=10)

    metric = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    assert run_frames(metric, frames) == []
    assert metric.rejections["too_far"] > 0

    pixels = engine()
    assert run_frames(pixels, frames) != []


def test_metric_mode_refuses_a_pair_whose_contact_point_is_above_the_horizon():
    # A ray through a pixel above the horizon never meets the road, so
    # there is no ground position to measure from and the pair is dropped
    # rather than guessed at.
    above = PLANE.horizon_y - 10.0
    frames = [[(1, VEHICLE, box_on_ground(400.0 + 6.0 * f, NEAR_ROW)),
               (2, PEDESTRIAN, box_on_ground(700.0, above))]
              for f in range(20)]

    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    assert run_frames(tracker, frames) == []
    assert tracker.rejections["above_horizon"] > 0


# ── mode selection and field population ────────────────────────────────
def test_pixel_mode_leaves_the_metric_fields_none():
    tracker = engine()
    assert tracker.metric is False
    frames = [[(1, VEHICLE, box_on_ground(4.0 * f, NEAR_ROW)),
               (2, PEDESTRIAN, box_on_ground(300.0 - 2.0 * f, NEAR_ROW))]
              for f in range(41)]
    events = run_frames(tracker, frames)

    assert len(events) == 1
    ev = events[0]
    assert ev.distance_m is None
    assert ev.closing_speed_mps is None
    assert ev.vehicle_speed_mps is None
    assert ev.distance_px == pytest.approx(78.0)


@pytest.mark.parametrize("kwargs", [
    {"ground_plane": PLANE},                 # plane but no metric threshold
    {"distance_threshold_m": 3.0},           # threshold but no plane
])
def test_metric_mode_needs_both_a_plane_and_a_metric_threshold(kwargs):
    # Half-configured metric mode must fall back to pixels, not silently
    # compare metres against a pixel threshold.
    tracker = engine(**kwargs)
    assert tracker.metric is False

    frames = [[(1, VEHICLE, box_on_ground(4.0 * f, NEAR_ROW)),
               (2, PEDESTRIAN, box_on_ground(300.0 - 2.0 * f, NEAR_ROW))]
              for f in range(41)]
    events = run_frames(tracker, frames)
    assert len(events) == 1
    assert events[0].distance_m is None


def test_mode_switches_to_metric_mid_stream_when_a_plane_is_attached():
    # Calibration solves part-way through a clip and hands the engine a
    # plane then, so the engine must change measurement mode without
    # losing the track history it has already accumulated.
    tracker = engine(cooldown_frames=2)
    pixel_events = run_frames(tracker, lateral_approach(FAR_ROW, 600.0, 2.0,
                                                        660.0, n_frames=6))
    assert pixel_events and pixel_events[0].distance_m is None

    tracker.ground_plane = PLANE
    tracker.distance_threshold_m = 20.0
    assert tracker.metric is True

    later = run_frames(tracker, lateral_approach(FAR_ROW, 612.0, 2.0, 660.0,
                                                 n_frames=20),
                       start_frame=6)
    assert later
    assert later[0].distance_m is not None
    assert later[0].closing_speed_mps is not None


def test_metric_mode_reports_the_projected_pixel_closing_speed():
    # Vehicle closing laterally at 6 px/frame while the pedestrian moves
    # down the image at 10 px/frame -- i.e. mostly across the line joining
    # them, which is exactly the motion the projection is there to discount.
    frames = [[(1, VEHICLE, box_on_ground(430.0 + 6.0 * f, NEAR_ROW)),
               (2, PEDESTRIAN, box_on_ground(700.0, NEAR_ROW + 10.0 * f))]
              for f in range(20)]
    tracker = engine(ground_plane=PLANE, distance_threshold_m=3.0)
    events = run_frames(tracker, frames)
    assert events

    ev = events[0]
    delta = (ev.vru_centroid[0] - ev.vehicle_centroid[0],
             ev.vru_centroid[1] - ev.vehicle_centroid[1])
    norm = (delta[0] ** 2 + delta[1] ** 2) ** 0.5
    relative = (0.0 - 6.0, 10.0 - 0.0)          # v_vru - v_vehicle, px/frame
    expected = -(relative[0] * delta[0] / norm + relative[1] * delta[1] / norm)

    assert ev.closing_speed_px_per_frame == pytest.approx(expected, rel=1e-6)


# ── the plane's own geometry ─────────────────────────────────────────────
def test_ground_plane_maps_pixels_below_the_horizon_and_refuses_those_above():
    assert PLANE.to_ground(640.0, NEAR_ROW) == pytest.approx((0.0, 8.333333), abs=1e-5)
    assert PLANE.to_ground(640.0, PLANE.horizon_y) is None
    assert PLANE.to_ground(640.0, PLANE.horizon_y - 50.0) is None
    assert PLANE.ground_distance((640.0, NEAR_ROW), (640.0, 200.0)) is None


def test_ground_plane_scale_shrinks_with_distance_up_the_image():
    # Same pixel gap, two rows, very different real distances: the reason
    # a pixel threshold cannot transfer between cameras or even between
    # parts of one frame.
    near = PLANE.ground_distance((600.0, NEAR_ROW), (660.0, NEAR_ROW))
    far = PLANE.ground_distance((600.0, FAR_ROW), (660.0, FAR_ROW))
    assert near == pytest.approx(0.5)
    assert far == pytest.approx(15.0)
    assert PLANE.pixels_per_metre(NEAR_ROW) == pytest.approx(120.0)
    assert PLANE.pixels_per_metre(FAR_ROW) == pytest.approx(4.0)
