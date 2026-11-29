"""
measure_conflict_sensitivity.py
How much the conflict count depends on the thresholds that produced it,
measured by replaying cached tracker output through the real
NearMissTracker.

The claim being tested
----------------------
METHODOLOGY.md §4: "The reduction came entirely from the three rules and
metric thresholds — no distance or TTC threshold was tightened, so
sensitivity was not traded away." The second half of that sentence is an
assertion about the threshold's influence, and it is measurable: sweep the
distance and TTC thresholds and see how fast the count moves. If a 25%
change in the distance threshold halves the count, then the headline
number is substantially a choice of threshold, and the published
reduction has to be read in that light.

This is not a precision/recall measurement and makes no claim to be one.
It is sensitivity analysis: it bounds how much of the published number is
a property of the footage rather than of the configuration.

Gate values: the repository does **not** record the gate settings used
for the committed `B_gates_*` runs (config.yaml ships all three gates
off), so the gate columns here use stated values of my own choosing and
are not a reproduction of those runs.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_conflict_sensitivity.py \
        --tracks outputs/validation/tracks/*.jsonl --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from src.calibration import GroundPlaneCalibrator
from src.near_miss import NearMissTracker
from tools.track_cache import clip_name, load_track_cache

MIN_FRAMES = 250
RETRY_EVERY = 100

# Chosen by me, not recovered from the repository (see module docstring).
GATE_MIN_VEHICLE_SPEED_PX = 1.0
METRIC_DISTANCE_THRESHOLD_M = 2.5


def replay(cache, distance_px: float, ttc_s: float, cooldown: int,
           history_len: int, velocity_window: int,
           min_vehicle_speed_px: float = 0.0,
           require_approach: bool = False,
           metric: bool = False,
           distance_threshold_m: float = METRIC_DISTANCE_THRESHOLD_M,
           min_frames: int = MIN_FRAMES,
           retry_every: int = RETRY_EVERY) -> Dict[str, object]:
    """Run the real conflict engine over cached tracks and count events.

    Metric mode replays the pipeline's own mid-clip switch: calibrate as
    the clip runs, adopt the first fit whose confidence is not "low", and
    only then measure in metres — so the count is comparable with the
    committed runs rather than with a hypothetical fully-calibrated pass.
    """
    engine = NearMissTracker(
        history_len=history_len,
        distance_threshold_px=distance_px,
        ttc_threshold_seconds=ttc_s,
        cooldown_frames=cooldown,
        fps=cache.fps,
        velocity_window=velocity_window,
        min_vehicle_speed_px=min_vehicle_speed_px,
        require_approach=require_approach,
    )
    calibrator = GroundPlaneCalibrator(frame_size=cache.frame_size, fps=cache.fps) \
        if metric else None
    adopted_at: Optional[int] = None
    events: List = []

    for ft in cache:
        if calibrator is not None:
            calibrator.observe(ft, ft.frame)
            if adopted_at is None and ft.frame >= min_frames \
                    and ft.frame % retry_every == 0:
                plane = calibrator.solve()
                if plane is not None and plane.confidence != "low":
                    engine.ground_plane = plane
                    engine.distance_threshold_m = distance_threshold_m
                    adopted_at = ft.frame
        events.extend(engine.update(ft, ft.frame, timestamp=ft.frame / cache.fps))

    return {
        "events": len(events),
        "distinct_pairs": len({(e.vehicle_id, e.vru_id) for e in events}),
        "metric_events": sum(1 for e in events if e.distance_m is not None),
        "metric_adopted_at_frame": adopted_at,
        "rejections": dict(engine.rejections),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tracks", nargs="+", required=True)
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()

    with open(args.config) as f:
        cfg = yaml.safe_load(f)["near_miss"]
    base_distance = float(cfg["distance_threshold_px"])
    base_ttc = float(cfg["ttc_threshold_seconds"])
    cooldown = int(cfg["cooldown_frames"])
    history_len = int(cfg.get("history_len", 15))
    velocity_window = int(cfg.get("velocity_window", 5))

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    configs: Dict[str, object] = {}

    for path in args.tracks:
        cache = load_track_cache(path)
        clip = clip_name(path)

        def run(label: str, **kw) -> Dict[str, object]:
            r = replay(cache, cooldown=cooldown, history_len=history_len,
                       velocity_window=velocity_window, **kw)
            rows.append({
                "clip": clip,
                "config": label,
                "distance_threshold_px": kw.get("distance_px"),
                "ttc_threshold_seconds": kw.get("ttc_s"),
                "min_vehicle_speed_px": kw.get("min_vehicle_speed_px", 0.0),
                "require_approach": kw.get("require_approach", False),
                "metric_mode": kw.get("metric", False),
                "events": r["events"],
                "distinct_pairs": r["distinct_pairs"],
                "metric_events": r["metric_events"],
                "metric_adopted_at_frame": r["metric_adopted_at_frame"],
                **{f"rej_{k}": v for k, v in r["rejections"].items()},
            })
            print(f"{clip:14s} {label:34s} events={r['events']:4d} "
                  f"pairs={r['distinct_pairs']:3d} metric={r['metric_events']:3d}")
            return r

        # Stage replay at the shipped configuration, then each gate alone,
        # then both, then metric mode: this separates "rules" from
        # "thresholds" the way the published table claims to.
        run("baseline", distance_px=base_distance, ttc_s=base_ttc)
        run("gate_vehicle_speed", distance_px=base_distance, ttc_s=base_ttc,
            min_vehicle_speed_px=GATE_MIN_VEHICLE_SPEED_PX)
        run("gate_require_approach", distance_px=base_distance, ttc_s=base_ttc,
            require_approach=True)
        run("both_gates", distance_px=base_distance, ttc_s=base_ttc,
            min_vehicle_speed_px=GATE_MIN_VEHICLE_SPEED_PX, require_approach=True)
        run("both_gates_metric", distance_px=base_distance, ttc_s=base_ttc,
            min_vehicle_speed_px=GATE_MIN_VEHICLE_SPEED_PX, require_approach=True,
            metric=True)

        # Threshold sweeps, gates off, so the sweep measures the threshold
        # and nothing else.
        for d in (40.0, 60.0, 80.0, 100.0, 120.0, 160.0):
            if d != base_distance:
                run(f"sweep_distance_{int(d)}px", distance_px=d, ttc_s=base_ttc)
        for t in (0.5, 0.75, 1.0, 2.0, 3.0):
            if t != base_ttc:
                run(f"sweep_ttc_{t}s", distance_px=base_distance, ttc_s=t)

    # Sensitivity: how many percent the count moves per percent of
    # threshold, around the shipped operating point.
    def count(clip: str, label: str) -> Optional[int]:
        for r in rows:
            if r["clip"] == clip and r["config"] == label:
                return int(r["events"])
        return None

    sensitivity: Dict[str, object] = {}
    for clip in sorted({r["clip"] for r in rows}):
        base = count(clip, "baseline")
        lo, hi = count(clip, "sweep_distance_60px"), count(clip, "sweep_distance_100px")
        elasticity = None
        if base and lo is not None and hi is not None:
            # central difference over +-25% of the 80 px threshold
            elasticity = round(((hi - lo) / base) / 0.5, 3)
        sensitivity[clip] = {
            "baseline_events": base,
            "events_at_60px": lo,
            "events_at_100px": hi,
            "distance_elasticity_of_count": elasticity,
            "events_at_ttc_0.75s": count(clip, "sweep_ttc_0.75s"),
            "events_at_ttc_3.0s": count(clip, "sweep_ttc_3.0s"),
        }

    csv_path = out_dir / "conflict_sensitivity.csv"
    fields: List[str] = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    json_path = out_dir / "conflict_sensitivity.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                "Cached ByteTrack output (tools/cache_tracks.py) replayed through "
                "src.near_miss.NearMissTracker at a range of thresholds and gate "
                "settings. Counts are events, matching the pipeline's own definition. "
                "'distance_elasticity_of_count' is the fractional change in event "
                "count per fractional change in the distance threshold, by central "
                "difference over +-25% of the shipped 80 px."),
            "caveat": (
                "Replay uses frame-index timestamps, while the committed runs logged "
                "wall-clock timestamps; TTC is computed from frame indices and fps in "
                "both, so counts are comparable but not guaranteed identical. The gate "
                f"values here (min_vehicle_speed_px={GATE_MIN_VEHICLE_SPEED_PX}, "
                f"distance_threshold_m={METRIC_DISTANCE_THRESHOLD_M}) are stated "
                "choices: the repository does not record the values used for the "
                "committed B_gates_* and final runs."),
            "shipped_config": {"distance_threshold_px": base_distance,
                               "ttc_threshold_seconds": base_ttc,
                               "cooldown_frames": cooldown},
            "sensitivity": sensitivity,
            "runs": rows,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
