"""Build web/src/data/report.json from committed run logs.

Why this lives in the repository
--------------------------------
The published site is driven entirely by this payload, and an earlier version
of this script lived in a scratch directory that was later cleared — so the
figures on the site could not be regenerated from the repo. Committed results
that cannot be rebuilt from committed inputs are not results. Everything this
reads is under outputs/, and everything it writes is derived.

Inputs, all committed:
    outputs/real/<clip>_nearmiss.csv            baseline events
    outputs/real/<clip>_density.csv             baseline per-frame counts
    outputs/real/B_gates_<clip>_nearmiss.csv    gates-only column
    outputs/real/final/<clip>_nearmiss.csv      evaluated events
    outputs/real/final/<clip>_density.csv       evaluated per-frame counts
    outputs/real/final/<clip>_run.json          calibration + rejection sidecar

Run:
    PYTHONPATH=. python3 tools/build_report.py
"""

from __future__ import annotations

import csv
import json
import statistics
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.analysis import load_run, rank_sites

ROOT = Path(__file__).resolve().parent.parent
REAL = ROOT / "outputs" / "real"
FINAL = REAL / "final"
OUT = ROOT / "web" / "src" / "data" / "report.json"
FPS = 25.0

# Provenance for each clip. Licences are load-bearing: two of the four are
# share-alike, so attribution has to travel with anything published.
SITES: Dict[str, Dict[str, str]] = {
    "yongedundas": dict(
        label="Yonge & Dundas", city="Toronto, Canada", cam="CAM-01",
        note="Signalised diagonal crossing, street-level camera, heavy pedestrian volume.",
        author="Raysonho @ Open Grid Scheduler / Grid Engine", licence="CC0",
        url="https://commons.wikimedia.org/wiki/File:DiagonalCrosswalkYongeDundas.webm"),
    "chiangmai": dict(
        label="Chiang Mai Junction", city="Chiang Mai, Thailand", cam="CAM-02",
        note="Signalised four-arm junction, fixed tripod, mixed car and motorcycle traffic.",
        author="Amada44", licence="CC BY-SA 4.0",
        url="https://commons.wikimedia.org/wiki/File:A_intersection_with_traffic_in_Chiang_Mai,_Thailand.ogv"),
    "shibuya": dict(
        label="Shibuya Crossing", city="Tokyo, Japan", cam="CAM-03",
        note="Elevated wide view of a scramble crossing at night; the hardest optical case.",
        author="Emran Kassim, Nagoya", licence="CC BY 2.0",
        url="https://commons.wikimedia.org/wiki/File:Shibuya_Crossing.ogv"),
    "gangtok": dict(
        label="6th Mile, Gangtok", city="Sikkim, India", cam="CAM-04",
        note="Congested hill road, no formal crossing, pedestrians share the carriageway.",
        author="Yatim Gurung", licence="CC BY-SA 4.0",
        url="https://commons.wikimedia.org/wiki/File:Traffic_Congestion,_6th_Mile,_Gangtok.webm"),
}

# Portrait source, so its conflict coordinates use a taller frame.
FRAME = {"gangtok": (720, 1280)}


def rows(path: Path) -> List[dict]:
    return list(csv.DictReader(path.open())) if path.exists() else []


def count(path: Path) -> Optional[int]:
    return len(rows(path)) if path.exists() else None


def thin(seq: list, n: int = 110) -> list:
    """Sub-sample a per-frame series to something a chart can draw."""
    if len(seq) <= n:
        return seq
    step = len(seq)/n
    return [seq[min(int(i*step), len(seq)-1)] for i in range(n)]


def sidecar(clip: str) -> Dict[str, Any]:
    """Calibration and rejection counts the pipeline recorded for this run.

    Absent for runs predating the sidecar; the report degrades to 'not
    solved' rather than inventing a ground plane.
    """
    p = FINAL / f"{clip}_run.json"
    return json.loads(p.read_text()) if p.exists() else {}


def build() -> dict:
    payload: Dict[str, Any] = {
        "sites": [],
        "generated_from": "real footage, CPU inference, yolov8n",
    }
    reports = []

    for clip, meta in SITES.items():
        nm, de = FINAL / f"{clip}_nearmiss.csv", FINAL / f"{clip}_density.csv"
        if not nm.exists() or not de.exists():
            raise SystemExit(f"missing evaluated logs for {clip}: run the pipeline first")

        report = load_run(meta["label"], str(nm), str(de), fps=FPS)
        reports.append(report)

        ev = rows(nm)
        dens = rows(de)
        side = sidecar(clip)

        ttcs = sorted(float(r["ttc_seconds"]) for r in ev) if ev else []
        metric_rows = [r for r in ev if (r.get("distance_m") or "").strip()]
        dists_m = sorted(float(r["distance_m"]) for r in metric_rows)

        series = thin([
            {"t": round(int(r["frame"])/FPS, 1), "v": int(r["vehicle"]),
             "p": int(r["pedestrian"]), "c": int(r["cyclist"])}
            for r in dens
        ])

        base = count(REAL / f"{clip}_nearmiss.csv")
        gates = count(REAL / f"B_gates_{clip}_nearmiss.csv")
        final = len(ev)
        dur = report.duration_s

        payload["sites"].append({
            "key": clip, **meta,
            "frames": report.frames,
            "duration_s": round(dur, 1),
            "mean_counts": {k: round(v, 2) for k, v in report.mean_counts.items()},
            "exposure_pair_seconds": round(report.exposure_pair_seconds, 1),
            "events": {"baseline": base, "gates": gates, "final": final},
            "rate_per_min": {
                "baseline": round(base/dur*60, 1) if base is not None and dur else None,
                "gates": round(gates/dur*60, 1) if gates is not None and dur else None,
                "final": round(final/dur*60, 1) if dur else None,
            },
            "cri": round(report.conflict_rate_index, 2)
                   if report.conflict_rate_index is not None else None,
            "distinct_pairs": report.distinct_pairs,
            "repeat_ratio": round(report.repeat_ratio, 2) if report.distinct_pairs else 0,
            "ttc_median": round(report.ttc_median, 2) if report.ttc_median else None,
            "ttc_all": [round(t, 2) for t in ttcs],
            "severe": report.severe_events,
            "dist_m_median": round(statistics.median(dists_m), 2) if dists_m else None,
            "metric_events": len(metric_rows),
            "calibration": side.get("calibration") or {"solved": False,
                                                       "diagnostics": side.get("diagnostics", "")},
            "rejections": side.get("rejections", {}),
            "event_times": [round(float(r["video_time_s"]), 2) for r in ev],
            "series": series,
            "conflict_points": [
                {"x": float(r["vru_x"]), "y": float(r["vru_y"]),
                 "ttc": float(r["ttc_seconds"]), "cat": r["vru_category"]}
                for r in ev if r.get("vru_x")
            ][:400],
            "findings": [
                {"code": f.code, "severity": f.severity, "headline": f.headline,
                 "evidence": f.evidence, "recommendation": f.recommendation}
                for f in report.findings
            ],
        })

    payload["ranked"] = [r.name for r in rank_sites(reports)]
    payload["totals"] = {
        k: sum(s["events"][k] or 0 for s in payload["sites"])
        for k in ("baseline", "gates", "final")
    }
    payload["total_duration_s"] = round(sum(s["duration_s"] for s in payload["sites"]), 1)
    payload["total_frames"] = sum(s["frames"] for s in payload["sites"])
    return payload


if __name__ == "__main__":
    data = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1))
    t = data["totals"]
    pct = round((1 - t["final"]/t["baseline"])*100) if t["baseline"] else 0
    print(f"wrote {OUT.relative_to(ROOT)}")
    print(f"  baseline {t['baseline']}  gates {t['gates']}  final {t['final']}  ({pct}% reduction)")
    for s in data["sites"]:
        cal = s["calibration"]
        tag = (f"calibrated {cal.get('camera_height_m')}m" if cal.get("solved") else "refused")
        print(f"  {s['key']:<13} {s['events']['baseline']:>4} -> {s['events']['final']:<4} {tag}")
