"""Self-calibration: can it invert a camera it was never told about?

Each recovery test forward-projects people of a known height standing on
a flat road, through a camera with a known height, horizon row and focal
length, and then asks GroundPlaneCalibrator to recover those three
numbers from the boxes alone.

The refusal tests matter just as much: abstaining on data that breaks the
flat-road assumption is a designed feature (one of the project's four
real cameras was rejected this way), so it is pinned here too.
"""

import math

import numpy as np
import pytest

from conftest import (CAMERAS, HANDHELD, HIGH_MAST, PEDESTRIAN, VEHICLE,
                      SyntheticCamera, detections, feed_calibrator,
                      walking_crowd)
from src.calibration import (PEDESTRIAN_HEIGHT_M, WALKING_SPEED_MPS,
                             GroundPlane, GroundPlaneCalibrator)

FPS = 25.0

# Tolerances for the noise-free inversion. The forward model is exactly
# the one calibration assumes, so these only have to absorb the robust
# fit's arithmetic, not any modelling error.
EXACT_REL_TOL = 0.01          # 1 % on camera height and focal length
EXACT_HORIZON_TOL_PX = 1.0


def calibrator(camera: SyntheticCamera, **kwargs) -> GroundPlaneCalibrator:
    return GroundPlaneCalibrator(frame_size=camera.frame_size, fps=FPS, **kwargs)


# ── recovery ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("camera_name", list(CAMERAS))
def test_calibration_recovers_a_known_camera_geometry(camera_name):
    camera = CAMERAS[camera_name]
    cal = calibrator(camera)
    feed_calibrator(cal, walking_crowd(camera, fps=FPS))

    plane = cal.solve()
    assert plane is not None
    assert plane.camera_height_m == pytest.approx(camera.camera_height_m,
                                                  rel=EXACT_REL_TOL)
    assert plane.horizon_y == pytest.approx(camera.horizon_y,
                                            abs=EXACT_HORIZON_TOL_PX)
    assert plane.focal_px == pytest.approx(camera.focal_px, rel=EXACT_REL_TOL)
    assert plane.focal_source == "walking-speed"
    assert plane.speed_median_mps == pytest.approx(WALKING_SPEED_MPS, rel=0.02)


@pytest.mark.parametrize("camera_name", list(CAMERAS))
def test_a_clean_fit_on_many_people_is_reported_as_high_confidence(camera_name):
    camera = CAMERAS[camera_name]
    cal = calibrator(camera)
    feed_calibrator(cal, walking_crowd(camera, fps=FPS, n_people=16))

    plane = cal.solve()
    assert plane.height_fit_r2 > 0.99
    assert plane.distinct_tracks == 16
    assert plane.confidence == "high"


def test_the_two_geometries_really_are_different_cameras():
    # Guards the recovery tests above from being trivially satisfiable: a
    # street-level camera and one several floors up disagree about what a
    # pixel is worth by nearly an order of magnitude, which is exactly the
    # problem calibration exists to solve.
    planes = {}
    for name, camera in CAMERAS.items():
        cal = calibrator(camera)
        feed_calibrator(cal, walking_crowd(camera, fps=FPS))
        planes[name] = cal.solve()

    low = planes["handheld_street_level"]
    high = planes["high_mast"]
    assert high.camera_height_m > 5 * low.camera_height_m
    assert low.pixels_per_metre(650.0) > 4 * high.pixels_per_metre(650.0)


def test_a_quiet_scene_with_few_people_still_calibrates_but_not_confidently():
    # The sampling loop deliberately loosens until there is enough to fit,
    # so a handful of pedestrians should produce a plane — reported at
    # medium confidence because it rests on few independent people.
    cal = calibrator(HANDHELD)
    feed_calibrator(cal, walking_crowd(HANDHELD, fps=FPS, n_people=7))

    plane = cal.solve()
    assert plane is not None
    assert plane.camera_height_m == pytest.approx(HANDHELD.camera_height_m,
                                                  rel=EXACT_REL_TOL)
    assert plane.distinct_tracks == 7
    assert plane.confidence == "medium"


def test_calibration_survives_a_minority_of_oversized_boxes():
    # The documented reason for a median-of-slopes fit rather than least
    # squares: contamination here is one-sided (boxes that over-state
    # height), which a squared-error fit would chase.
    frames = walking_crowd(HIGH_MAST, fps=FPS, n_people=16)
    corrupted = []
    for f, entries in enumerate(frames):
        row = []
        for i, (tid, cid, box) in enumerate(entries):
            if i % 5 == 0:                    # 20 % of observations
                x1, y1, x2, y2 = box
                row.append((tid, cid, (x1, y2 - (y2 - y1) * 1.6, x2, y2)))
            else:
                row.append((tid, cid, box))
        corrupted.append(row)

    cal = calibrator(HIGH_MAST)
    feed_calibrator(cal, corrupted)
    plane = cal.solve()

    assert plane is not None
    assert plane.camera_height_m == pytest.approx(HIGH_MAST.camera_height_m,
                                                  rel=0.05)


def test_calibration_tolerates_box_measurement_noise():
    # +-1.5 px of jitter on every box edge. Tolerance is stated loosely
    # because the fit is being asked to absorb real measurement error, not
    # because the maths is uncertain.
    noise_rng = np.random.default_rng(7)
    frames = walking_crowd(HIGH_MAST, fps=FPS, n_people=16)
    noisy = []
    for entries in frames:
        row = []
        for tid, cid, box in entries:
            jitter = noise_rng.uniform(-1.5, 1.5, size=4)
            row.append((tid, cid, tuple(np.asarray(box) + jitter)))
        noisy.append(row)

    cal = calibrator(HIGH_MAST)
    feed_calibrator(cal, noisy)
    plane = cal.solve()

    assert plane is not None
    assert plane.camera_height_m == pytest.approx(HIGH_MAST.camera_height_m,
                                                  rel=0.15)
    assert plane.horizon_y == pytest.approx(HIGH_MAST.horizon_y, abs=40.0)


def test_focal_length_is_declared_assumed_when_people_only_walk_across_view():
    # Depth is the only thing focal length is observable through, so a
    # crowd moving across the view leaves it unconstrained. The calibrator
    # must fall back to an assumed field of view AND say so, because
    # lateral distance stays exact while depth now carries real error.
    camera = HANDHELD
    cal = calibrator(camera)
    cross_speed = 1.8                     # clearly faster than the 1.35 prior
    frames = []
    for f in range(40):
        entries = []
        for p in range(16):
            depth = 8.0 + p
            lateral = -3.0 + cross_speed * f / FPS
            entries.append((p, PEDESTRIAN, camera.project(lateral, depth)))
        frames.append(entries)
    feed_calibrator(cal, frames)

    plane = cal.solve()
    assert plane is not None
    assert plane.focal_source == "assumed-fov"
    assert plane.focal_px == pytest.approx(
        camera.frame_size[0] / (2 * math.tan(math.radians(30))))
    assert plane.confidence != "high"
    # Camera height depends only on the height regression, so it survives.
    assert plane.camera_height_m == pytest.approx(camera.camera_height_m,
                                                  rel=EXACT_REL_TOL)


def diagonal_crowd(camera: SyntheticCamera, angle_deg: float,
                   n_people: int = 16, n_frames: int = 40,
                   speed_mps: float = WALKING_SPEED_MPS):
    """A crowd walking at `angle_deg` away from the camera's depth axis.

    0 deg is straight away from the camera, 90 deg is straight across the
    view. Everyone still walks at exactly the 1.35 m/s the method assumes.
    """
    a = math.radians(angle_deg)
    near = 8.0 if camera.camera_height_m < 5 else 25.0
    step = 2.0 if camera.camera_height_m < 5 else 4.0
    frames = []
    for f in range(n_frames):
        entries = []
        for p in range(n_people):
            depth = near + step * p + speed_mps * math.cos(a) * f / FPS
            lateral = -2.0 + 0.3 * p + speed_mps * math.sin(a) * f / FPS
            entries.append((p, PEDESTRIAN, camera.project(lateral, depth)))
        frames.append(entries)
    return frames


FOCAL_BUG = (
    "BUG in src/calibration.py::solve. Focal length is solved by the single "
    "ratio focal = probe * (1.35 / measured_speed), which assumes measured "
    "walking speed is proportional to focal length. It is only proportional for "
    "motion purely in depth: measured speed is "
    "hypot(lateral, depth * probe / focal), so any lateral component in the "
    "crowd's motion makes the ratio OVER-estimate focal, and therefore "
    "over-state every depth and every metric distance derived from it. For the "
    "high-mast geometry the error is +5% at 30 deg off the depth axis, +11% at "
    "45 deg, +19% at 60 deg and +27% at 80 deg; only motion exactly along the "
    "depth axis is unbiased. It is invisible to the caller: the one guard "
    "(lateral_only >= WALKING_SPEED_MPS) does not trip, speed_median_mps still "
    "comes back at ~1.35 so the fit looks self-consistent, and the plane is "
    "reported as HIGH confidence. The code's own comment says the ratio has 'a "
    "search only as a fallback for pathological inputs', but no search is "
    "implemented; a 1-D solve for the focal whose median measured speed is 1.35 "
    "would recover it correctly at any angle."
)


@pytest.mark.parametrize("angle_deg", [
    0.0,
    30.0,
    60.0,
    80.0,
])
def test_focal_length_is_recovered_whichever_way_people_walk(angle_deg):
    # Walking direction is not something a deployment can control, so the
    # recovered focal must not depend on it. Camera height does not: it
    # comes from the height regression and is exact at every angle, which
    # is asserted here to show the failure is specific to focal/depth.
    cal = calibrator(HIGH_MAST)
    feed_calibrator(cal, diagonal_crowd(HIGH_MAST, angle_deg))
    plane = cal.solve()

    assert plane is not None
    assert plane.camera_height_m == pytest.approx(HIGH_MAST.camera_height_m,
                                                  rel=EXACT_REL_TOL)
    assert plane.focal_source == "walking-speed"
    assert plane.focal_px == pytest.approx(HIGH_MAST.focal_px, rel=0.05)


def test_diagonal_walking_does_not_bias_the_focal_fit():
    # Regression guard. Focal used to be solved by a single ratio that
    # assumed walking was purely in depth, so a crowd crossing at an angle
    # inflated focal — and every depth and metric distance with it — by up
    # to 27%, while still reporting a plausible median speed and HIGH
    # confidence. The per-track closed form has no such blind spot; this
    # fails if anyone reinstates the shortcut.
    cal = calibrator(HIGH_MAST)
    feed_calibrator(cal, diagonal_crowd(HIGH_MAST, 60.0))
    plane = cal.solve()

    assert plane.focal_px == pytest.approx(HIGH_MAST.focal_px, rel=0.02)
    assert plane.speed_median_mps == pytest.approx(WALKING_SPEED_MPS, abs=0.1)


# ── abstention ──────────────────────────────────────────────────────────
def test_calibration_refuses_pure_noise(rng):
    # Box heights unrelated to the row the feet sit on: there is no ground
    # plane in this data and none must be invented.
    cal = calibrator(HANDHELD)
    frames = []
    for f in range(40):
        entries = []
        for p in range(16):
            y2 = float(rng.uniform(350, 700))
            box_h = float(rng.uniform(40, 300))
            box_w = box_h / 3.0
            x = float(rng.uniform(200, 1000))
            entries.append((p, PEDESTRIAN,
                            (x - box_w / 2, y2 - box_h, x + box_w / 2, y2)))
        frames.append(entries)
    feed_calibrator(cal, frames)

    plane = cal.solve()
    assert plane is None or plane.confidence == "low"


def test_calibration_refuses_data_with_no_height_falloff():
    # The hill-road signature: apparent height does not shrink with
    # distance up the image, so the flat-ground model has no solution.
    cal = calibrator(HANDHELD)
    frames = []
    for f in range(40):
        entries = []
        for p in range(16):
            y2 = 400.0 + 15.0 * p
            box_h, box_w = 90.0, 30.0
            x = 300.0 + 30.0 * p
            entries.append((p, PEDESTRIAN,
                            (x - box_w / 2, y2 - box_h, x + box_w / 2, y2)))
        frames.append(entries)
    feed_calibrator(cal, frames)

    assert cal.solve() is None


def test_calibration_refuses_an_inverted_height_relationship():
    # People appearing *taller* the further up the image they stand is
    # geometrically impossible on a road plane; the slope goes negative
    # and the fit must be rejected rather than yielding a negative
    # camera height.
    cal = calibrator(HANDHELD)
    frames = []
    for f in range(40):
        entries = []
        for p in range(16):
            y2 = 400.0 + 15.0 * p
            box_h = 300.0 - 10.0 * p
            box_w = box_h / 3.0
            x = 300.0 + 30.0 * p
            entries.append((p, PEDESTRIAN,
                            (x - box_w / 2, y2 - box_h, x + box_w / 2, y2)))
        frames.append(entries)
    feed_calibrator(cal, frames)

    assert cal.solve() is None


def test_calibration_refuses_an_implausible_mount_height():
    # A consistent fit can still be nonsense: this geometry implies a
    # camera 70 m above the road, outside the accepted band.
    absurd = SyntheticCamera((1920, 1080), horizon_y=100.0,
                             camera_height_m=70.0, focal_px=1500.0)
    cal = calibrator(absurd)
    feed_calibrator(cal, walking_crowd(absurd, fps=FPS, n_people=16,
                                       first_depth=110.0, depth_step=6.0))

    assert cal.diagnostics["clean_observations"] > 100   # data was usable
    assert cal.solve() is None                           # and still refused


def test_calibration_refuses_when_it_has_barely_seen_anybody():
    cal = calibrator(HANDHELD)
    feed_calibrator(cal, walking_crowd(HANDHELD, fps=FPS, n_people=1,
                                       n_frames=10))

    assert cal.solve() is None


# ── observation filtering ───────────────────────────────────────────────
def test_boxes_clipped_by_the_frame_edge_are_not_measurements():
    # A cut-off box's height is a lower bound, not a measurement, and
    # biases the fit one way with no way to correct it afterwards.
    cal = calibrator(HANDHELD)
    _, frame_h = HANDHELD.frame_size
    frames = []
    for f in range(40):
        entries = []
        for p in range(16):
            box_h = 120.0 + 5.0 * p
            entries.append((p, PEDESTRIAN,
                            (0.0, frame_h - box_h, 40.0, float(frame_h))))
        frames.append(entries)
    feed_calibrator(cal, frames)

    assert cal.diagnostics["clean_observations"] == 0
    assert cal.solve() is None


def test_squat_boxes_are_rejected_as_merged_detections():
    # Wider than 1/1.4 of its height is usually two people merged into one
    # detection, whose height says nothing about either of them.
    cal = calibrator(HANDHELD)
    frames = [[(p, PEDESTRIAN, (400.0, 400.0, 400.0 + 100.0, 400.0 + 100.0))
               for p in range(16)] for _ in range(40)]
    feed_calibrator(cal, frames)

    assert cal.diagnostics["clean_observations"] == 0


def test_only_the_pedestrian_class_is_observed():
    cal = calibrator(HANDHELD)
    frames = walking_crowd(HANDHELD, fps=FPS)
    as_vehicles = [[(tid, VEHICLE, box) for tid, _, box in entries]
                   for entries in frames]
    feed_calibrator(cal, as_vehicles)

    assert cal.diagnostics["pedestrian_tracks"] == 0
    assert cal.solve() is None


def test_diagnostics_explain_a_fit_without_re_running_it():
    cal = calibrator(HANDHELD)
    feed_calibrator(cal, walking_crowd(HANDHELD, fps=FPS, n_people=16,
                                       n_frames=40))
    d = cal.diagnostics

    assert d["pedestrian_tracks"] == 16
    assert d["clean_observations"] == 16 * 40
    assert d["tracks_over_5_frames"] == 16


def test_an_empty_frame_is_harmless_to_the_calibrator():
    cal = calibrator(HANDHELD)
    for f in range(5):
        cal.observe(detections([]), f)
    assert cal.diagnostics["pedestrian_tracks"] == 0
    assert cal.solve() is None


# ── the confidence gate itself ──────────────────────────────────────────
@pytest.mark.parametrize("tracks,r2,focal_source,expected", [
    (3, 0.99, "walking-speed", "low"),       # too few independent people
    (20, 0.20, "walking-speed", "low"),      # fit is bad
    (20, 0.99, "assumed-fov", "medium"),     # depth carries real error
    (10, 0.99, "walking-speed", "medium"),   # few people
    (20, 0.50, "walking-speed", "medium"),   # mediocre fit
    (20, 0.99, "walking-speed", "high"),
])
def test_confidence_rests_on_independent_people_and_fit_quality(
        tracks, r2, focal_source, expected):
    plane = GroundPlane(horizon_y=300.0, camera_height_m=5.0, focal_px=1000.0,
                        principal_x=640.0, frame_size=(1280, 720), samples=200,
                        distinct_tracks=tracks, height_fit_r2=r2,
                        speed_median_mps=1.35, focal_source=focal_source)
    assert plane.confidence == expected


def test_pedestrian_height_prior_is_the_one_the_method_documents():
    # The whole metric scale hangs off this constant; a silent change to it
    # would rescale every published distance.
    assert PEDESTRIAN_HEIGHT_M == pytest.approx(1.70)
    assert WALKING_SPEED_MPS == pytest.approx(1.35)
