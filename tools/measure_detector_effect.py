"""
measure_detector_effect.py
Does a better detector change the conflict output?

Why this is worth measuring
---------------------------
`measure_detection_gap.py` establishes how many boxes yolov8n misses
relative to a larger model. That is a statement about one stage. This
tool answers the question an engineer actually asks next: does the
missing detection change the *answer*? It replays the real conflict
engine over two cached track sets from the same clips — one from
yolov8n, one from yolov8s — at the same thresholds, and compares.

It is particularly pointed for the clip the project reports as
unmeasured. README.md: "Shibuya returned zero conflicts because detection
recall on a low-resolution night view is the binding constraint." If a
larger detector produces conflicts on that clip at unchanged thresholds,
the zero was a detector artefact, exactly as claimed. If it still
produces zero, the explanation is incomplete and should say so.

This is not a precision measurement: neither count is known to be right.
It bounds how much of the published count is a property of the detector.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_detector_effect.py \
        --tracks-dir outputs/validation/tracks --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from tools.measure_conflict_sensitivity import (
    GATE_MIN_VEHICLE_SPEED_PX,
    METRIC_DISTANCE_THRESHOLD_M,
    replay,
)
from tools.track_cache import load_track_cache


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks-dir", default="outputs/validation/tracks")
    ap.add_argument("--clips", nargs="+",
                    default=["yongedundas", "chiangmai", "shibuya", "gangtok"])
    ap.add_argument("--models", nargs="+", default=["yolov8n", "yolov8s"])
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)["near_miss"]
    common = dict(
        distance_px=float(cfg["distance_threshold_px"]),
        ttc_s=float(cfg["ttc_threshold_seconds"]),
        cooldown=int(cfg["cooldown_frames"]),
        history_len=int(cfg.get("history_len", 15)),
        velocity_window=int(cfg.get("velocity_window", 5)),
    )

    tracks_dir = Path(args.tracks_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    for clip in args.clips:
        for model in args.models:
            path = tracks_dir / f"{clip}_{model}.jsonl"
            if not path.exists():
                print(f"skip {clip}/{model}: no cache")
                continue
            cache = load_track_cache(str(path))
            base = replay(cache, **common)
            gated = replay(cache, min_vehicle_speed_px=GATE_MIN_VEHICLE_SPEED_PX,
                           require_approach=True, metric=True, **common)
            track_rows = cache.meta.get("track_rows")
            rows.append({
                "clip": clip,
                "detector": model,
                "frames": len(cache),
                "track_rows": track_rows,
                "baseline_events": base["events"],
                "baseline_distinct_pairs": base["distinct_pairs"],
                "gated_metric_events": gated["events"],
                "gated_metric_mode_events": gated["metric_events"],
                "metric_adopted_at_frame": gated["metric_adopted_at_frame"],
            })
            print(f"{clip:14s} {model:9s} track_rows={track_rows} "
                  f"baseline_events={base['events']:4d} "
                  f"gated+metric={gated['events']:4d} "
                  f"(metric adopted @{gated['metric_adopted_at_frame']})")

    comparison: Dict[str, object] = {}
    for clip in args.clips:
        per = {r["detector"]: r for r in rows if r["clip"] == clip}
        if len(per) < 2:
            continue
        a, b = args.models[0], args.models[1]
        if a not in per or b not in per:
            continue
        comparison[clip] = {
            f"{a}_baseline_events": per[a]["baseline_events"],
            f"{b}_baseline_events": per[b]["baseline_events"],
            "baseline_event_ratio": (
                round(per[b]["baseline_events"] / per[a]["baseline_events"], 3)
                if per[a]["baseline_events"] else None),
            f"{a}_track_rows": per[a]["track_rows"],
            f"{b}_track_rows": per[b]["track_rows"],
            "track_row_ratio": (
                round(per[b]["track_rows"] / per[a]["track_rows"], 3)
                if per[a]["track_rows"] else None),
        }

    csv_path = out_dir / "detector_effect_on_conflicts.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    json_path = out_dir / "detector_effect_on_conflicts.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                "Detection + ByteTrack was cached at full frame rate with yolov8n and "
                "with yolov8s (tools/cache_tracks.py), and both caches were replayed "
                "through src.near_miss.NearMissTracker at config.yaml's unchanged "
                "thresholds. 'gated_metric' additionally applies "
                f"min_vehicle_speed_px={GATE_MIN_VEHICLE_SPEED_PX}, require_approach "
                f"and distance_threshold_m={METRIC_DISTANCE_THRESHOLD_M} once "
                "self-calibration adopts a plane."),
            "caveat": ("Neither count is known to be correct — no labels exist. This "
                       "measures the detector's influence on the published number, "
                       "not accuracy."),
            "runs": rows,
            "comparison": comparison,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
