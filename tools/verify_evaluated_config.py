"""
verify_evaluated_config.py
Checks whether a pinned configuration actually reproduces the published
event counts.

Why this is a measurement and not bookkeeping
---------------------------------------------
`config.evaluated.yaml` states that it is the configuration behind the
published "+ calibration" column, reconstructed after the original scratch
config was lost. A reconstruction is a hypothesis: either it reproduces
the committed logs or it does not. This tool replays the cached tracker
output through the real conflict engine using exactly that file's values
and compares the resulting counts with the committed logs, so the claim
is settled by running it rather than by reading it.

Caveat on exactness: the replay reuses cached detection + tracking output
rather than re-decoding the video, and it drives the engine with frame
indices for timestamps where the original run passed wall-clock elapsed
time. TTC is computed from frame indices and fps in both, so the counts
are comparable; small differences do not by themselves falsify the
configuration, and the tool reports the difference rather than a verdict.

Usage:
    PYTHONPATH=. python3 -W ignore tools/verify_evaluated_config.py \
        --config config.evaluated.yaml --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from tools.measure_conflict_sensitivity import replay
from tools.track_cache import load_track_cache

# Counts in the committed outputs/real/final/ logs, which are also the
# figures published in README.md.
PUBLISHED_FINAL = {"yongedundas": 38, "chiangmai": 19, "shibuya": 0, "gangtok": 33}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.evaluated.yaml")
    ap.add_argument("--tracks-dir", default="outputs/validation/tracks")
    ap.add_argument("--detector", default="yolov8n")
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        raise SystemExit(f"{cfg_path} does not exist")
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)
    nm = cfg["near_miss"]
    calib = cfg.get("calibration") or {}

    settings = dict(
        distance_px=float(nm["distance_threshold_px"]),
        ttc_s=float(nm["ttc_threshold_seconds"]),
        cooldown=int(nm["cooldown_frames"]),
        history_len=int(nm.get("history_len", 15)),
        velocity_window=int(nm.get("velocity_window", 5)),
        min_vehicle_speed_px=float(nm.get("min_vehicle_speed_px", 0.0)),
        require_approach=bool(nm.get("require_approach", False)),
        metric=bool(calib.get("enabled")),
        distance_threshold_m=float(calib.get("distance_threshold_m", 2.5)),
        min_frames=int(calib.get("min_frames", 250)),
        retry_every=int(calib.get("retry_every", 100)),
    )

    rows: List[Dict[str, object]] = []
    for clip, published in PUBLISHED_FINAL.items():
        path = Path(args.tracks_dir) / f"{clip}_{args.detector}.jsonl"
        if not path.exists():
            print(f"skip {clip}: no cached tracks at {path}")
            continue
        cache = load_track_cache(str(path))
        result = replay(cache, **settings)
        rows.append({
            "clip": clip,
            "config": str(cfg_path),
            "replay_events": result["events"],
            "published_events": published,
            "difference": result["events"] - published,
            "relative_difference": (round((result["events"] - published) / published, 3)
                                    if published else None),
            "metric_mode_events": result["metric_events"],
            "metric_adopted_at_frame": result["metric_adopted_at_frame"],
            "distinct_pairs": result["distinct_pairs"],
        })
        print(f"{clip:14s} replay={result['events']:3d} published={published:3d} "
              f"diff={result['events'] - published:+d} "
              f"(metric events {result['metric_events']}, "
              f"adopted @{result['metric_adopted_at_frame']})")

    total_replay = sum(int(r["replay_events"]) for r in rows)
    total_published = sum(int(r["published_events"]) for r in rows)
    print(f"{'TOTAL':14s} replay={total_replay:3d} published={total_published:3d} "
          f"diff={total_replay - total_published:+d}")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "evaluated_config_reproduction.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    json_path = out_dir / "evaluated_config_reproduction.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": ("Cached yolov8n ByteTrack output replayed through "
                       "src.near_miss.NearMissTracker using the values in the named "
                       "config file, including mid-clip self-calibration on that file's "
                       "schedule, compared with the committed outputs/real/final/ counts."),
            "caveat": ("Replay reuses cached detection/tracking and uses frame-index "
                       "timestamps; the original run re-decoded the video and logged "
                       "wall-clock timestamps. Counts are comparable, not guaranteed "
                       "identical."),
            "config_file": str(cfg_path),
            "settings_used": settings,
            "per_clip": rows,
            "total_replay": total_replay,
            "total_published": total_published,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
