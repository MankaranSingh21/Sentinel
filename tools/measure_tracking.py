"""
measure_tracking.py
Tracking stability on the real clips, measured from cached tracker output.

What can and cannot be measured here
------------------------------------
A true ID-switch count needs per-object ground truth: you have to know
that these two boxes are the same car. No such labels exist, so this tool
does **not** report ID switches, MOTA or IDF1. It reports what the tracker
output alone can support:

  * **unique IDs vs. simultaneous presence.** If a junction never holds
    more than 6 vehicles at once but the tracker issued 60 vehicle IDs in
    a minute, either 60 vehicles drove through or the tracker is
    fragmenting. The ratio bounds the problem.
  * **track lifetime distribution.** A tracker that re-identifies well
    produces long tracks; fragmentation shows up as a mass of very short
    ones. The share of tracks shorter than half a second is reported
    because a track that short cannot support a velocity estimate, let
    alone a TTC — so it is a direct measure of how much tracker output is
    unusable by near_miss.py.
  * **ID churn** — new IDs issued per second of footage.
  * **re-identification gaps.** A track whose frames are not contiguous
    was lost and recovered. That is ByteTrack's lost-track buffer working,
    and the amount of it quantifies how occluded the scene is.
  * **positional discontinuity** — consecutive-frame centroid
    displacement as a fraction of the track's own box diagonal. A road
    user cannot move a large fraction of its own size in 1/25 s at these
    scales, so a large value is the signature of an ID being handed to a
    different object. The whole distribution is reported (median, p99,
    max) rather than one count at one threshold, because a count alone
    cannot distinguish "no switches" from "threshold too loose". It is a
    *proxy* for an ID switch, not a count of them: a switch between two
    objects that are close together moves the centroid hardly at all and
    is invisible here.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_tracking.py \
        --tracks outputs/validation/tracks/*.jsonl --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from tools.track_cache import CATEGORY_NAMES, clip_name, load_track_cache

# A track must survive this long to give near_miss.py a velocity estimate
# worth anything: velocity_window defaults to 5 frames and TTC is computed
# over it, so anything under ~half a second is noise.
SHORT_TRACK_SECONDS = 0.5

# Displacement thresholds, as a multiple of the box diagonal, above which
# a frame-to-frame move is suspicious (0.25) or implausible (0.5) for the
# same object.
JUMP_FRACTION_OF_DIAGONAL = 0.5
SUSPICIOUS_FRACTION_OF_DIAGONAL = 0.25


@dataclass
class TrackStats:
    first_frame: int
    last_frame: int
    frames_seen: int
    category: str
    jumps: int = 0
    suspicious: int = 0
    steps: int = 0
    step_ratios: List[float] = None

    @property
    def span(self) -> int:
        return self.last_frame - self.first_frame + 1

    @property
    def gap_frames(self) -> int:
        return self.span - self.frames_seen


def measure(path: str) -> Dict[str, object]:
    cache = load_track_cache(path)
    fps = cache.fps
    stats: Dict[int, TrackStats] = {}
    last_seen: Dict[int, tuple] = {}
    concurrent: Dict[str, List[int]] = defaultdict(list)

    for ft in cache:
        per_cat: Dict[str, int] = defaultdict(int)
        for box, tid, cid in zip(ft.xyxy, ft.tracker_id, ft.class_id):
            category = CATEGORY_NAMES.get(int(cid), "unknown")
            per_cat[category] += 1
            tid = int(tid)
            cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            diag = float(np.hypot(box[2] - box[0], box[3] - box[1]))
            s = stats.get(tid)
            if s is None:
                stats[tid] = TrackStats(ft.frame, ft.frame, 1, category, step_ratios=[])
            else:
                s.last_frame = ft.frame
                s.frames_seen += 1
                prev = last_seen.get(tid)
                if prev is not None and ft.frame - prev[2] == 1 and diag > 1e-6:
                    ratio = float(np.hypot(cx - prev[0], cy - prev[1])) / diag
                    s.steps += 1
                    s.step_ratios.append(ratio)
                    if ratio > JUMP_FRACTION_OF_DIAGONAL:
                        s.jumps += 1
                    if ratio > SUSPICIOUS_FRACTION_OF_DIAGONAL:
                        s.suspicious += 1
            last_seen[tid] = (cx, cy, ft.frame)
        for category in ("vehicle", "pedestrian", "cyclist"):
            concurrent[category].append(per_cat.get(category, 0))

    frames = len(cache)
    duration = frames / fps if fps else 0.0
    short_frames = SHORT_TRACK_SECONDS * fps

    out: Dict[str, object] = {
        "clip": clip_name(path),
        "frames": frames,
        "duration_s": round(duration, 2),
        "fps": fps,
        "weights": cache.meta.get("weights"),
        "track_rows": cache.meta.get("track_rows"),
        "per_category": {},
    }
    for category in ("vehicle", "pedestrian", "cyclist"):
        tracks = [s for s in stats.values() if s.category == category]
        lifetimes = np.asarray([s.frames_seen for s in tracks], dtype=float)
        conc = np.asarray(concurrent[category], dtype=float)
        steps = sum(s.steps for s in tracks)
        jumps = sum(s.jumps for s in tracks)
        suspicious = sum(s.suspicious for s in tracks)
        ratios = np.asarray([r for s in tracks for r in (s.step_ratios or [])],
                            dtype=float)
        with_gaps = [s for s in tracks if s.gap_frames > 0]
        out["per_category"][category] = {
            "unique_track_ids": len(tracks),
            "mean_simultaneous": round(float(conc.mean()) if conc.size else 0.0, 3),
            "max_simultaneous": int(conc.max()) if conc.size else 0,
            "ids_per_max_simultaneous": (
                round(len(tracks) / float(conc.max()), 2) if conc.size and conc.max() else None),
            "new_ids_per_second": round(len(tracks) / duration, 3) if duration else None,
            "median_lifetime_frames": (
                round(float(np.median(lifetimes)), 1) if lifetimes.size else None),
            "median_lifetime_seconds": (
                round(float(np.median(lifetimes)) / fps, 2) if lifetimes.size and fps else None),
            "p90_lifetime_frames": (
                round(float(np.percentile(lifetimes, 90)), 1) if lifetimes.size else None),
            "share_shorter_than_0.5s": (
                round(float((lifetimes < short_frames).mean()), 4) if lifetimes.size else None),
            "tracks_with_reid_gaps": len(with_gaps),
            "share_with_reid_gaps": (
                round(len(with_gaps) / len(tracks), 4) if tracks else None),
            "total_gap_frames": sum(s.gap_frames for s in tracks),
            "consecutive_frame_steps": steps,
            "step_ratio_median": (
                round(float(np.median(ratios)), 4) if ratios.size else None),
            "step_ratio_p99": (
                round(float(np.percentile(ratios, 99)), 4) if ratios.size else None),
            "step_ratio_max": (
                round(float(ratios.max()), 4) if ratios.size else None),
            "steps_over_0.25_diagonal": suspicious,
            "share_steps_over_0.25_diagonal": (
                round(suspicious / steps, 5) if steps else None),
            "steps_over_0.5_diagonal": jumps,
            "share_steps_over_0.5_diagonal": (
                round(jumps / steps, 5) if steps else None),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", nargs="+", required=True)
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    results = [measure(p) for p in args.tracks]
    rows: List[Dict[str, object]] = []
    for r in results:
        for category, m in r["per_category"].items():
            row = {"clip": r["clip"], "weights": r["weights"], "frames": r["frames"],
                   "duration_s": r["duration_s"], "category": category}
            row.update(m)
            rows.append(row)
            print(f"{r['clip']:14s} {str(r['weights']).split('/')[-1]:12s} {category:11s} "
                  f"ids={m['unique_track_ids']:4d} "
                  f"max_concurrent={m['max_simultaneous']:3d} "
                  f"median_life={m['median_lifetime_seconds']}s "
                  f"short<0.5s={m['share_shorter_than_0.5s']} "
                  f"step_ratio p99={m['step_ratio_p99']} max={m['step_ratio_max']}")

    csv_path = out_dir / "tracking_stability.csv"
    fields: List[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    json_path = out_dir / "tracking_stability.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                "Computed from cached ByteTrack output (tools/cache_tracks.py) on the "
                "four evaluation clips. No per-object ground truth exists, so ID "
                "switches are NOT counted. The step-ratio fields are a proxy: "
                "consecutive-frame centroid displacement divided by the track's own "
                "box diagonal, with counts above "
                f"{SUSPICIOUS_FRACTION_OF_DIAGONAL} and {JUMP_FRACTION_OF_DIAGONAL}."),
            "short_track_threshold_seconds": SHORT_TRACK_SECONDS,
            "jump_fraction_of_diagonal": JUMP_FRACTION_OF_DIAGONAL,
            "suspicious_fraction_of_diagonal": SUSPICIOUS_FRACTION_OF_DIAGONAL,
            "clips": results,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
