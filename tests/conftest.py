"""Shared fixtures and synthetic-input builders for the Sentinel test suite.

Everything here is pure geometry: no video, no model weights, no network.
A "frame" is just a `supervision.Detections` holding boxes, track ids and
class ids, which is exactly the interface `NearMissTracker.update`,
`DensityTracker.update` and `GroundPlaneCalibrator.observe` consume.
"""

from __future__ import annotations

import pathlib
import sys
from typing import Iterable, List, Sequence, Tuple

import numpy as np
import pytest
import supervision as sv

# Let `pytest -q` work from the repo root without PYTHONPATH gymnastics.
ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.calibration import PEDESTRIAN_HEIGHT_M  # noqa: E402

# Class ids as src/*.py's ID_TO_CATEGORY defines them.
VEHICLE = 0
PEDESTRIAN = 1
CYCLIST = 2


# ── frame builders ──────────────────────────────────────────────────────
def box_at(cx: float, cy: float, w: float = 40.0, h: float = 40.0) -> Tuple[float, ...]:
    """xyxy box centred on (cx, cy). Centroid geometry is what the conflict
    engine measures distance between."""
    return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)


def box_on_ground(cx: float, ground_y: float, w: float = 40.0,
                  h: float = 40.0) -> Tuple[float, ...]:
    """xyxy box whose *bottom edge* sits on `ground_y`. Zone membership and
    metric-mode geometry both key off the bottom-centre ground-contact
    point, so tests that care about those must pin it explicitly."""
    return (cx - w / 2.0, ground_y - h, cx + w / 2.0, ground_y)


def detections(entries: Sequence[Tuple[int, int, Sequence[float]]]) -> sv.Detections:
    """Build a Detections from (track_id, class_id, xyxy) triples."""
    if not entries:
        return sv.Detections(
            xyxy=np.empty((0, 4), dtype=np.float32),
            class_id=np.empty((0,), dtype=int),
            tracker_id=np.empty((0,), dtype=int),
        )
    return sv.Detections(
        xyxy=np.array([e[2] for e in entries], dtype=np.float32).reshape(-1, 4),
        class_id=np.array([e[1] for e in entries], dtype=int),
        tracker_id=np.array([e[0] for e in entries], dtype=int),
    )


def empty_detections() -> sv.Detections:
    return detections([])


# ── scenario driving ────────────────────────────────────────────────────
class Mover:
    """A track moving with constant velocity, present over a frame range."""

    def __init__(self, track_id: int, class_id: int, start, velocity,
                 first_frame: int = 0, last_frame: int | None = None,
                 size: Tuple[float, float] = (40.0, 40.0)):
        self.track_id = track_id
        self.class_id = class_id
        self.start = np.asarray(start, dtype=float)
        self.velocity = np.asarray(velocity, dtype=float)
        self.first_frame = first_frame
        self.last_frame = last_frame
        self.size = size

    def present(self, frame_idx: int) -> bool:
        if frame_idx < self.first_frame:
            return False
        return self.last_frame is None or frame_idx <= self.last_frame

    def entry(self, frame_idx: int):
        cx, cy = self.start + self.velocity * frame_idx
        return (self.track_id, self.class_id,
                box_at(cx, cy, self.size[0], self.size[1]))


def run_movers(tracker, movers: Iterable[Mover], n_frames: int) -> List:
    """Feed `n_frames` frames of constant-velocity movers to a conflict
    engine and return every event it emitted."""
    movers = list(movers)
    events = []
    for f in range(n_frames):
        frame = [m.entry(f) for m in movers if m.present(f)]
        events.extend(tracker.update(detections(frame), frame_idx=f))
    return events


def run_frames(tracker, frames: Sequence[Sequence[Tuple[int, int, Sequence[float]]]],
               start_frame: int = 0) -> List:
    """Feed explicitly-specified frames (for scenarios that are not constant
    velocity) and return every event."""
    events = []
    for offset, entries in enumerate(frames):
        events.extend(tracker.update(detections(entries),
                                     frame_idx=start_frame + offset))
    return events


# ── calibration: synthetic pedestrian projection ────────────────────────
class SyntheticCamera:
    """A pinhole camera looking at a flat road, used to *forward* project
    people of known height so calibration can be asked to invert it.

    This is the exact model src/calibration.py assumes:
        y_feet  = horizon_y + focal * camera_height / depth
        x_feet  = principal_x + lateral * (y_feet - horizon_y) / camera_height
        box_h   = (y_feet - horizon_y) * person_height / camera_height
    """

    def __init__(self, frame_size: Tuple[int, int], horizon_y: float,
                 camera_height_m: float, focal_px: float):
        self.frame_size = frame_size
        self.horizon_y = horizon_y
        self.camera_height_m = camera_height_m
        self.focal_px = focal_px

    @property
    def principal_x(self) -> float:
        return self.frame_size[0] / 2.0

    def project(self, lateral_m: float, depth_m: float,
                person_height_m: float = PEDESTRIAN_HEIGHT_M,
                aspect: float = 3.0) -> Tuple[float, ...]:
        d = self.focal_px * self.camera_height_m / depth_m   # y_feet - horizon
        y2 = self.horizon_y + d
        x = self.principal_x + lateral_m * d / self.camera_height_m
        box_h = d * person_height_m / self.camera_height_m
        box_w = box_h / aspect
        return (x - box_w / 2.0, y2 - box_h, x + box_w / 2.0, y2)


# Two real-world-ish geometries: a street-level handheld view and a camera
# several floors up. The pixel thresholds that work on one are meaningless
# on the other, which is the whole reason calibration exists.
HANDHELD = SyntheticCamera((1280, 720), horizon_y=300.0,
                           camera_height_m=1.7, focal_px=1100.0)
HIGH_MAST = SyntheticCamera((1920, 1080), horizon_y=150.0,
                            camera_height_m=12.0, focal_px=1500.0)

CAMERAS = {"handheld_street_level": HANDHELD, "high_mast": HIGH_MAST}


def walking_crowd(camera: SyntheticCamera, fps: float = 25.0,
                  n_people: int = 16, n_frames: int = 40,
                  speed_mps: float = 1.35,
                  first_depth: float | None = None,
                  depth_step: float | None = None):
    """Frames of `n_people` adults walking directly away from the camera at
    `speed_mps`, each starting at a different depth and lateral offset.

    Motion is in depth rather than across the view on purpose: the focal
    length is only observable through depth, so a crowd strolling across
    the frame leaves it unconstrained (calibration says so by reporting
    focal_source="assumed-fov").
    """
    near = first_depth if first_depth is not None else (
        8.0 if camera.camera_height_m < 5 else 25.0)
    step = depth_step if depth_step is not None else (
        2.0 if camera.camera_height_m < 5 else 4.0)
    frames = []
    for f in range(n_frames):
        entries = []
        for p in range(n_people):
            depth = near + step * p + speed_mps * f / fps
            lateral = -3.0 + 0.4 * p
            entries.append((p, PEDESTRIAN, camera.project(lateral, depth)))
        frames.append(entries)
    return frames


def feed_calibrator(calibrator, frames, start_frame: int = 0) -> None:
    for offset, entries in enumerate(frames):
        calibrator.observe(detections(entries), start_frame + offset)


@pytest.fixture
def rng():
    """Seeded generator — a refusal test must refuse reproducibly."""
    return np.random.default_rng(1234)
