"""
measure_calibration.py
Correctness measurement for the project's headline innovation:
self-calibration of a metric ground plane.

Why this is possible without a human
------------------------------------
Calibration is the one stage whose ground truth can be *constructed*. A
synthetic camera has a known height, horizon row and focal length; project
synthetic pedestrians of known height walking at a known speed onto its
image plane, hand the resulting boxes to `GroundPlaneCalibrator`, and the
recovered parameters can be compared with the numbers that generated
them. Nothing here is a guess about real footage: it is a closed-loop
test of whether the solver inverts its own forward model, plus a
measurement of how fast it degrades when its priors are violated.

What is measured, per geometry
------------------------------
  * horizon row error, in pixels
  * camera height error, absolute and relative
  * focal length error, relative
  * end-to-end metric error: for random pairs of ground points, the
    recovered plane's `ground_distance` against the true distance. This
    is the number that actually matters, because it is what the conflict
    threshold is expressed in.

Five conditions, chosen to test a specific claim each
-----------------------------------------------------
  `ideal`          exact 1.7 m pedestrians at exactly 1.35 m/s — does the
                   solver invert its forward model at all?
  `realistic`      pedestrian height spread (sd 0.07 m), walking speed
                   spread (sd 0.25 m/s) and 2 px box jitter — how much
                   error does the real world's variation cause?
  `depth_only`     pedestrians walking straight toward or away from the
                   camera, the one case where the focal solve's "speed
                   scales linearly with focal" shortcut is exact.
  `lateral_only`   pedestrians walking across the view, where depth
                   barely affects observed speed. The module claims it
                   detects this and falls back to an assumed field of
                   view: does it?
  `broken_ground`  a grade that changes partway down the road, so the
                   height-vs-row relation is no longer one straight line
  `sloped_ground`  a uniform hill, which breaks the flat-ground
                   assumption — the claim is that the confidence gate
                   refuses rather than returning a wrong plane
                   (README: the Gangtok camera).
  `few_people`     only four pedestrians — the claim is that confidence
                   drops to "low" so the pipeline will not use the fit.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_calibration.py \
        --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from src.calibration import (
    PEDESTRIAN_HEIGHT_M,
    WALKING_SPEED_MPS,
    GroundPlane,
    GroundPlaneCalibrator,
)

SHOULDER_WIDTH_M = 0.50   # keeps synthetic boxes well past the 1.4 aspect gate


@dataclass
class FakeTrackerOutput:
    """The three fields GroundPlaneCalibrator.observe() reads off
    supervision's Detections. Using a stand-in keeps this measurement
    free of the detector and tracker, so a calibration error cannot be
    blamed on them."""
    xyxy: np.ndarray
    tracker_id: np.ndarray
    class_id: np.ndarray


@dataclass(frozen=True)
class Geometry:
    """A synthetic camera. These are the numbers the solver must recover."""
    name: str
    width: int
    height: int
    camera_height_m: float
    focal_px: float
    horizon_y: float
    fps: float = 25.0

    def project(self, lateral_m: float, depth_m: float) -> Optional[Tuple[float, float]]:
        """Ground point -> (foot column, foot row). None behind the camera."""
        if depth_m <= 1e-6:
            return None
        d = self.focal_px * self.camera_height_m / depth_m      # rows below horizon
        return (self.width / 2 + self.focal_px * lateral_m / depth_m,
                self.horizon_y + d)


@dataclass(frozen=True)
class Condition:
    name: str
    height_sd_m: float = 0.0
    speed_sd_mps: float = 0.0
    box_jitter_px: float = 0.0
    heading: str = "mixed"        # "mixed" | "depth" | "lateral"
    ground_slope: float = 0.0     # metres of rise per metre of depth
    slope_breaks: bool = False    # grade only applies beyond 30 m -> kinked
    n_pedestrians: int = 20
    expectation: str = ""


CONDITIONS = (
    Condition("ideal", expectation="recover all three parameters"),
    Condition("realistic", height_sd_m=0.07, speed_sd_mps=0.25, box_jitter_px=2.0,
              expectation="small error from human variation"),
    Condition("depth_only", height_sd_m=0.07, box_jitter_px=2.0, heading="depth",
              expectation="the focal solve's linearity shortcut is exact here"),
    Condition("lateral_only", height_sd_m=0.07, box_jitter_px=2.0, heading="lateral",
              expectation="focal unconstrained -> assumed-fov fallback"),
    Condition("sloped_ground", height_sd_m=0.07, box_jitter_px=2.0, ground_slope=0.12,
              expectation="flat-ground assumption broken -> refuse or low confidence"),
    Condition("broken_ground", height_sd_m=0.07, box_jitter_px=2.0, ground_slope=0.25,
              slope_breaks=True,
              expectation="non-linear ground -> fit quality should collapse"),
    Condition("few_people", height_sd_m=0.07, box_jitter_px=2.0, n_pedestrians=4,
              expectation="too little evidence -> low confidence"),
)


def synthesise(geom: Geometry, cond: Condition, seed: int) -> GroundPlaneCalibrator:
    """Build a calibrator fed only with boxes a real pedestrian at a known
    place on a known ground plane would produce."""
    rng = np.random.default_rng(seed)
    calib = GroundPlaneCalibrator(frame_size=(geom.width, geom.height), fps=geom.fps)

    track_id = 0
    for _ in range(cond.n_pedestrians):
        track_id += 1
        person_h = PEDESTRIAN_HEIGHT_M + rng.normal(0, cond.height_sd_m)
        speed = max(0.3, WALKING_SPEED_MPS + rng.normal(0, cond.speed_sd_mps))
        # Spread people over depth so the height-vs-row regression has a
        # lever arm; depth range is what a junction view actually spans.
        depth = float(rng.uniform(8.0, 60.0))
        lateral = float(rng.uniform(-12.0, 12.0))
        # heading 0 walks away from the camera (depth only); pi/2 walks
        # across it (lateral only); "mixed" is what a real crowd does.
        if cond.heading == "depth":
            heading = float(rng.choice([0.0, math.pi]))
        elif cond.heading == "lateral":
            heading = float(rng.choice([math.pi / 2, -math.pi / 2]))
        else:
            heading = float(rng.uniform(0, 2 * math.pi))
        n_frames = int(rng.integers(40, 90))

        for f in range(n_frames):
            t = f / geom.fps
            x = lateral + speed * t * math.sin(heading)
            z = depth + speed * t * math.cos(heading)
            if z <= 2.0:
                break
            # A slope makes the feet sit at the wrong row for their depth,
            # which is exactly how a hill road breaks the linear model.
            rise_from = 30.0 if cond.slope_breaks else 0.0
            rise = cond.ground_slope * max(0.0, z - rise_from) if cond.slope_breaks \
                else cond.ground_slope * (z - depth)
            effective_cam_h = geom.camera_height_m - rise
            if effective_cam_h <= 0.5:
                break
            d = geom.focal_px * effective_cam_h / z
            foot_row = geom.horizon_y + d
            foot_col = geom.width / 2 + geom.focal_px * x / z
            box_h = d * person_h / effective_cam_h
            box_w = d * SHOULDER_WIDTH_M / effective_cam_h
            j = cond.box_jitter_px
            x1 = foot_col - box_w / 2 + (rng.normal(0, j) if j else 0.0)
            x2 = foot_col + box_w / 2 + (rng.normal(0, j) if j else 0.0)
            y2 = foot_row + (rng.normal(0, j) if j else 0.0)
            y1 = foot_row - box_h + (rng.normal(0, j) if j else 0.0)
            # Off-frame or edge-clipped boxes are what the calibrator
            # already refuses; emitting them would test its filter, not
            # its solver, so they are simply dropped here too.
            if x1 < 8 or y1 < 8 or x2 > geom.width - 8 or y2 > geom.height - 8:
                continue
            calib.observe(FakeTrackerOutput(
                xyxy=np.array([[x1, y1, x2, y2]], dtype=float),
                tracker_id=np.array([track_id]),
                class_id=np.array([1]),           # pedestrian
            ), frame_idx=f)
    return calib


def metric_error(geom: Geometry, plane: GroundPlane, seed: int,
                 n_pairs: int = 400) -> Dict[str, float]:
    """End-to-end check: does the recovered plane measure real distances?

    Random pairs of true ground points are projected with the true camera,
    then measured back with the recovered plane. This folds every
    parameter error into the one number the conflict threshold cares
    about — distance in metres between two road users.
    """
    rng = np.random.default_rng(seed + 7919)
    rel_errors: List[float] = []
    abs_errors: List[float] = []
    tries = 0
    while len(rel_errors) < n_pairs and tries < n_pairs * 40:
        tries += 1
        z1, z2 = rng.uniform(8, 60), rng.uniform(8, 60)
        x1, x2 = rng.uniform(-12, 12), rng.uniform(-12, 12)
        p1, p2 = geom.project(x1, z1), geom.project(x2, z2)
        if p1 is None or p2 is None:
            continue
        if not (0 <= p1[0] <= geom.width and 0 <= p1[1] <= geom.height):
            continue
        if not (0 <= p2[0] <= geom.width and 0 <= p2[1] <= geom.height):
            continue
        true_d = math.hypot(x1 - x2, z1 - z2)
        if true_d < 0.5:
            continue
        est = plane.ground_distance((p1[0], p1[1]), (p2[0], p2[1]))
        if est is None:
            continue
        abs_errors.append(abs(est - true_d))
        rel_errors.append(abs(est - true_d) / true_d)
    if not rel_errors:
        return {"pairs": 0}
    return {
        "pairs": len(rel_errors),
        "median_rel_error": float(np.median(rel_errors)),
        "p90_rel_error": float(np.percentile(rel_errors, 90)),
        "median_abs_error_m": float(np.median(abs_errors)),
    }


GEOMETRIES = (
    # name, W, H, camera height, focal, horizon row
    Geometry("street_level_1.7m_wide", 1280, 720, 1.7, 900.0, 120.0),
    Geometry("pole_4m_normal", 1280, 720, 4.0, 1100.0, 90.0),
    Geometry("mast_8m_normal", 1280, 720, 8.0, 1200.0, 60.0),
    Geometry("rooftop_12m_tele", 1280, 720, 12.0, 2000.0, 30.0),
    Geometry("portrait_6m", 720, 1280, 6.0, 800.0, 150.0),
    Geometry("low_res_night_3m", 960, 720, 3.0, 700.0, 110.0),
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="outputs/validation")
    ap.add_argument("--repeats", type=int, default=3,
                    help="random seeds per (geometry, condition)")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    for geom in GEOMETRIES:
        for cond in CONDITIONS:
            for rep in range(args.repeats):
                seed = abs(hash((geom.name, cond.name, rep))) % (2**31)
                calib = synthesise(geom, cond, seed)
                diag = calib.diagnostics
                plane = calib.solve()
                row: Dict[str, object] = {
                    "geometry": geom.name,
                    "condition": cond.name,
                    "repeat": rep,
                    "true_camera_height_m": geom.camera_height_m,
                    "true_focal_px": geom.focal_px,
                    "true_horizon_y": geom.horizon_y,
                    "pedestrian_tracks_observed": diag["pedestrian_tracks"],
                    "clean_observations": diag["clean_observations"],
                    "solved": plane is not None,
                }
                if plane is None:
                    row.update({"confidence": "refused", "usable_by_pipeline": False})
                else:
                    row.update({
                        "recovered_camera_height_m": round(plane.camera_height_m, 4),
                        "recovered_focal_px": round(plane.focal_px, 2),
                        "recovered_horizon_y": round(plane.horizon_y, 2),
                        "camera_height_abs_error_m": round(
                            abs(plane.camera_height_m - geom.camera_height_m), 4),
                        "camera_height_rel_error": round(
                            abs(plane.camera_height_m - geom.camera_height_m)
                            / geom.camera_height_m, 4),
                        "focal_rel_error": round(
                            abs(plane.focal_px - geom.focal_px) / geom.focal_px, 4),
                        "horizon_abs_error_px": round(
                            abs(plane.horizon_y - geom.horizon_y), 2),
                        "height_fit_r2": round(plane.height_fit_r2, 4),
                        "focal_source": plane.focal_source,
                        "confidence": plane.confidence,
                        "distinct_tracks": plane.distinct_tracks,
                        "samples": plane.samples,
                        # the pipeline only adopts a plane whose confidence
                        # is not "low", so that is the gate that matters
                        "usable_by_pipeline": plane.confidence != "low",
                    })
                    row.update({f"metric_{k}": (round(v, 4) if isinstance(v, float) else v)
                                for k, v in metric_error(geom, plane, seed).items()})
                rows.append(row)
                print(f"{geom.name:26s} {cond.name:14s} rep{rep} -> "
                      + ("REFUSED" if plane is None else
                         f"h={plane.camera_height_m:6.2f}m (true {geom.camera_height_m:5.2f}) "
                         f"f={plane.focal_px:7.0f} (true {geom.focal_px:7.0f}) "
                         f"R2={plane.height_fit_r2:.2f} {plane.confidence:6s} "
                         f"{plane.focal_source}"), flush=True)

    fields: List[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    csv_path = out_dir / "calibration_synthetic.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # Per-condition summary, over the geometries where the pipeline would
    # actually have adopted the fit. Averaging a refused fit's error with a
    # used fit's error would hide the abstention, which is the point of the
    # confidence gate.
    summary: Dict[str, Dict[str, object]] = {}
    for cond in CONDITIONS:
        sub = [r for r in rows if r["condition"] == cond.name]
        used = [r for r in sub if r.get("usable_by_pipeline")]
        def med(key: str) -> Optional[float]:
            vals = [r[key] for r in used if isinstance(r.get(key), (int, float))]
            return round(float(np.median(vals)), 4) if vals else None
        summary[cond.name] = {
            "expectation": cond.expectation,
            "runs": len(sub),
            "solved": sum(1 for r in sub if r["solved"]),
            "adopted_by_pipeline": len(used),
            "refused_or_low_confidence": len(sub) - len(used),
            "median_camera_height_rel_error_when_adopted": med("camera_height_rel_error"),
            "median_horizon_abs_error_px_when_adopted": med("horizon_abs_error_px"),
            "median_focal_rel_error_when_adopted": med("focal_rel_error"),
            "median_ground_distance_rel_error_when_adopted": med("metric_median_rel_error"),
            "focal_sources": sorted({str(r.get("focal_source")) for r in used}),
        }
    json_path = out_dir / "calibration_synthetic_summary.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                "Synthetic pedestrians of known height walking at known speed on a "
                "known ground plane are projected with a known camera; the boxes are "
                "fed to src.calibration.GroundPlaneCalibrator and the recovered "
                "parameters are compared with the generating values. Ground-distance "
                "error is measured by projecting random true ground-point pairs and "
                "measuring them back through the recovered plane."),
            "pedestrian_height_prior_m": PEDESTRIAN_HEIGHT_M,
            "walking_speed_prior_mps": WALKING_SPEED_MPS,
            "geometries": [g.name for g in GEOMETRIES],
            "repeats_per_cell": args.repeats,
            "conditions": summary,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
