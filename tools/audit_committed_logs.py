"""
audit_committed_logs.py
Checks the numbers README.md and METHODOLOGY.md publish against the CSV
logs committed in outputs/real/.

Why this counts as validation
-----------------------------
It does not validate the detector — nothing here says whether an event is
real. What it does validate is the *chain of custody*: the project claims
every figure on the site is traceable to a committed log, and that claim
is checkable by recounting the logs. It also surfaces the composition of
the headline number, which the published table does not show: how many of
the 90 "+ calibration" events were actually measured in metres, and how
the event rate changed within a clip at the moment metric mode engaged.

Usage:
    PYTHONPATH=. python3 -W ignore tools/audit_committed_logs.py \
        --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

CLIPS = ("yongedundas", "chiangmai", "shibuya", "gangtok")

# The published table, transcribed from README.md ("Result on real
# footage") so a mismatch between page and logs shows up as a failure
# here rather than going unnoticed.
PUBLISHED = {
    "yongedundas": {"baseline": 155, "gates": 123, "final": 38},
    "chiangmai": {"baseline": 28, "gates": 18, "final": 19},
    "shibuya": {"baseline": 0, "gates": 0, "final": 0},
    "gangtok": {"baseline": 44, "gates": 33, "final": 33},
}
PUBLISHED_TOTALS = {"baseline": 227, "gates": 174, "final": 90}

# Where each stage's log lives, relative to the repository root.
STAGE_PATHS = {
    "baseline": "outputs/real/{clip}_nearmiss.csv",
    "gates": "outputs/real/B_gates_{clip}_nearmiss.csv",
    "metric_run": "outputs/real/C_metric_{clip}_nearmiss.csv",
    "final": "outputs/real/final/{clip}_nearmiss.csv",
}


def read_rows(path: Path) -> List[dict]:
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="outputs/validation")
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    mismatches: List[str] = []
    totals: Dict[str, int] = {k: 0 for k in STAGE_PATHS}

    for clip in CLIPS:
        for stage, template in STAGE_PATHS.items():
            path = Path(template.format(clip=clip))
            events = read_rows(path)
            totals[stage] += len(events)
            metric = [e for e in events if (e.get("distance_m") or "").strip()]
            pixel = [e for e in events if not (e.get("distance_m") or "").strip()]
            frames_metric = sorted(int(e["frame"]) for e in metric)
            frames_pixel = sorted(int(e["frame"]) for e in pixel)
            published = PUBLISHED[clip].get(stage)
            if published is not None and published != len(events):
                mismatches.append(
                    f"{clip}/{stage}: README says {published}, log has {len(events)}")
            rows.append({
                "clip": clip,
                "stage": stage,
                "log": str(path),
                "log_exists": path.exists(),
                "events_in_log": len(events),
                "published_in_readme": published,
                "matches_published": (None if published is None
                                      else published == len(events)),
                "events_with_metric_distance": len(metric),
                "events_pixel_only": len(pixel),
                "first_metric_event_frame": frames_metric[0] if frames_metric else None,
                "last_pixel_event_frame": frames_pixel[-1] if frames_pixel else None,
                "distinct_pairs": len({(e.get("vehicle_id"), e.get("vru_id"))
                                       for e in events}),
            })

    # Composition of the headline number, and the within-clip rate change
    # at the moment metric mode engaged. The rate change is the sharpest
    # evidence in the committed logs for the calibration claim — with the
    # caveat that traffic is not stationary over a clip, so a signal phase
    # can produce the same signature.
    composition: Dict[str, object] = {}
    for clip in CLIPS:
        events = read_rows(Path(STAGE_PATHS["final"].format(clip=clip)))
        density = read_rows(Path(f"outputs/real/final/{clip}_density.csv"))
        n_frames = len(density)
        metric_frames = sorted(int(e["frame"]) for e in events
                               if (e.get("distance_m") or "").strip())
        pixel_frames = sorted(int(e["frame"]) for e in events
                              if not (e.get("distance_m") or "").strip())
        switch = metric_frames[0] if metric_frames else None
        block: Dict[str, object] = {
            "frames_in_clip": n_frames,
            "events_total": len(events),
            "events_metric_mode": len(metric_frames),
            "events_pixel_mode": len(pixel_frames),
            "first_metric_event_frame": switch,
        }
        if switch is not None and n_frames:
            before = sum(1 for f in pixel_frames + metric_frames if f < switch)
            after = sum(1 for f in pixel_frames + metric_frames if f >= switch)
            frames_after = max(n_frames - switch, 1)
            block.update({
                "events_per_1000_frames_before_switch":
                    round(before / max(switch, 1) * 1000, 1),
                "events_per_1000_frames_after_switch":
                    round(after / frames_after * 1000, 1),
                "caveat": ("the switch frame is not a controlled intervention — "
                           "traffic composition changes over a clip, so this "
                           "before/after is suggestive, not causal"),
            })
        composition[clip] = block

    csv_path = out_dir / "committed_log_audit.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    total_check = {
        stage: {"log_total": totals[stage],
                "published_total": PUBLISHED_TOTALS.get(stage),
                "matches": PUBLISHED_TOTALS.get(stage) == totals[stage]
                if stage in PUBLISHED_TOTALS else None}
        for stage in STAGE_PATHS
    }
    json_path = out_dir / "committed_log_audit.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": ("Row counts of the committed outputs/real/ event logs, compared "
                       "with the table published in README.md, plus the metric/pixel "
                       "composition of each log."),
            "scope": ("This audits traceability only. It says nothing about whether any "
                      "logged event is a real conflict — that needs human labels."),
            "per_clip_per_stage": rows,
            "totals": total_check,
            "mismatches": mismatches,
            "headline_composition": composition,
        }, f, indent=2)

    for stage, t in total_check.items():
        print(f"{stage:11s} logs total {t['log_total']:4d} "
              f"published {t['published_total']} -> {t['matches']}")
    print(f"mismatches: {mismatches or 'none'}")
    for clip, block in composition.items():
        print(f"{clip:14s} final {block['events_total']:3d} events, "
              f"{block['events_metric_mode']} in metric mode, "
              f"switch at frame {block['first_metric_event_frame']}")
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
