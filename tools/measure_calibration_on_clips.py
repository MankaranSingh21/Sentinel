"""
measure_calibration_on_clips.py
Calibration behaviour on the four real clips, replayed from cached
tracker output.

There is no ground truth for these cameras, so this does NOT report
accuracy. What it reports is **stability**, which is measurable and which
the project's claims depend on:

  * the solve is re-attempted as the clip progresses (the pipeline does
    this every `retry_every` frames until a fit is adopted). Running it at
    every retry point shows how much the recovered camera height, horizon
    and focal length move as evidence accumulates. A parameter that is
    still drifting by tens of percent at the end of the clip is not a
    measurement of the camera, it is a measurement of the last few
    pedestrians.
  * which clips are refused, and for what reason — the README claims the
    confidence gate rejected the hill-road camera rather than returning a
    wrong plane. The diagnostics say whether that is what happened.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_calibration_on_clips.py \
        --tracks outputs/validation/tracks/*.jsonl --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from src.calibration import GroundPlaneCalibrator
from tools.track_cache import clip_name, load_track_cache

# Matches src/pipeline.py's defaults, so the replay follows the same
# schedule the production run would have followed.
MIN_FRAMES = 250
RETRY_EVERY = 100


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", nargs="+", required=True)
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    per_clip: Dict[str, object] = {}

    for path in args.tracks:
        cache = load_track_cache(path)
        clip = clip_name(path)
        calib = GroundPlaneCalibrator(frame_size=cache.frame_size, fps=cache.fps)
        history: List[Dict[str, object]] = []
        first_adopted: Optional[Dict[str, object]] = None

        for ft in cache:
            calib.observe(ft, ft.frame)
            if ft.frame >= MIN_FRAMES and ft.frame % RETRY_EVERY == 0:
                plane = calib.solve()
                entry: Dict[str, object] = {
                    "clip": clip,
                    "frame": ft.frame,
                    "solved": plane is not None,
                    **{f"diag_{k}": v for k, v in calib.diagnostics.items()},
                }
                if plane is not None:
                    entry.update({
                        "camera_height_m": round(plane.camera_height_m, 3),
                        "horizon_y": round(plane.horizon_y, 1),
                        "focal_px": round(plane.focal_px, 1),
                        "height_fit_r2": round(plane.height_fit_r2, 4),
                        "focal_source": plane.focal_source,
                        "confidence": plane.confidence,
                        "distinct_tracks": plane.distinct_tracks,
                        "samples": plane.samples,
                        "speed_median_mps": round(plane.speed_median_mps, 3),
                    })
                    if first_adopted is None and plane.confidence != "low":
                        first_adopted = dict(entry)
                history.append(entry)
                rows.append(entry)

        solved = [h for h in history if h["solved"]]
        heights = [float(h["camera_height_m"]) for h in solved]
        focals = [float(h["focal_px"]) for h in solved]
        horizons = [float(h["horizon_y"]) for h in solved]
        per_clip[clip] = {
            "frames": len(cache),
            "frame_size": list(cache.frame_size),
            "solve_attempts": len(history),
            "solves_returned": len(solved),
            "first_adopted_frame": (first_adopted or {}).get("frame"),
            "first_adopted_camera_height_m": (first_adopted or {}).get("camera_height_m"),
            "first_adopted_confidence": (first_adopted or {}).get("confidence"),
            "final_camera_height_m": heights[-1] if heights else None,
            "final_horizon_y": horizons[-1] if horizons else None,
            "final_focal_px": focals[-1] if focals else None,
            "final_confidence": solved[-1]["confidence"] if solved else None,
            "final_r2": solved[-1]["height_fit_r2"] if solved else None,
            "camera_height_range_m": (
                [round(min(heights), 3), round(max(heights), 3)] if heights else None),
            "camera_height_spread_over_final_m": (
                round((max(heights) - min(heights)) / heights[-1], 4)
                if heights and heights[-1] else None),
            "focal_range_px": (
                [round(min(focals), 1), round(max(focals), 1)] if focals else None),
            "diagnostics_at_end": calib.diagnostics,
        }
        print(f"{clip:14s} attempts {len(history):2d} solved {len(solved):2d} "
              f"final h={per_clip[clip]['final_camera_height_m']} m "
              f"f={per_clip[clip]['final_focal_px']} "
              f"R2={per_clip[clip]['final_r2']} "
              f"conf={per_clip[clip]['final_confidence']} "
              f"range={per_clip[clip]['camera_height_range_m']}")

    csv_path = out_dir / "calibration_on_clips.csv"
    fields: List[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    json_path = out_dir / "calibration_on_clips.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                f"Cached ByteTrack output replayed into GroundPlaneCalibrator, solving "
                f"every {RETRY_EVERY} frames from frame {MIN_FRAMES} (src/pipeline.py's "
                f"schedule). Reports stability of the recovered parameters, not "
                f"accuracy: these cameras have no surveyed ground truth."),
            "clips": per_clip,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
