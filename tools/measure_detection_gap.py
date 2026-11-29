"""
measure_detection_gap.py
Quantifies what the production detector (yolov8n) misses, using a larger
model's output as the reference.

The claim being tested
----------------------
README.md: "Shibuya returned zero conflicts because detection recall on a
low-resolution night view is the binding constraint." That is an
assertion about the detector, and it is testable without a human: run a
substantially larger model over the same frames at the same operating
point and measure how much the small one fails to reproduce.

The honest framing
------------------
yolov8s / yolov8m output is **not ground truth**. A box only the larger
model finds may be a real road user the small model missed, or a false
positive the large model invented. So what is reported here is
*agreement*, and both directions of it:

  * `recall_vs_reference` — the share of the larger model's boxes that
    yolov8n also found. Low values are evidence of missed detections.
  * `precision_vs_reference` — the share of yolov8n's boxes the larger
    model confirms. Low values are evidence of spurious detections.

Agreement with an independent, strictly stronger model is the best
available proxy for recall without labels, and the asymmetry between the
two numbers is what carries information. Where yolov8s and yolov8m agree
with each other but not with yolov8n, a missed detection is the
parsimonious explanation.

Both models are run at the pipeline's own conf/iou thresholds from
config.yaml, so this measures the deployed operating point rather than
each model's best achievable one.

Usage:
    PYTHONPATH=. python3 -W ignore tools/measure_detection_gap.py \
        --detections-dir outputs/validation/detections --out-dir outputs/validation
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.evaluation import compare_detections, load_detections_jsonl

CATEGORIES = ("vehicle", "pedestrian", "cyclist")


def _load(path: Path) -> Tuple[list, Dict[str, object]]:
    dets = load_detections_jsonl(str(path))
    meta_path = Path(str(path) + ".meta.json")
    meta: Dict[str, object] = {}
    if meta_path.exists():
        with open(meta_path) as f:
            meta = json.load(f)
    return dets, meta


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--detections-dir", default="outputs/validation/detections")
    ap.add_argument("--out-dir", default="outputs/validation")
    ap.add_argument("--clips", nargs="+",
                    default=["yongedundas", "chiangmai", "shibuya", "gangtok"])
    ap.add_argument("--under-test", default="yolov8n")
    ap.add_argument("--references", nargs="+", default=["yolov8s", "yolov8m"])
    ap.add_argument("--iou", type=float, default=0.5)
    args = ap.parse_args()

    det_dir = Path(args.detections_dir)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: List[Dict[str, object]] = []
    blocks: List[Dict[str, object]] = []

    # Every pairing worth reporting: the small model against each larger
    # one, and the two larger ones against each other. The last pair is
    # the control — it says how much of the disagreement is just "two
    # models never agree exactly".
    pairs = [(args.under_test, r) for r in args.references]
    if len(args.references) >= 2:
        pairs.append((args.references[0], args.references[1]))

    for clip in args.clips:
        for test_tag, ref_tag in pairs:
            test_path = det_dir / f"{clip}_{test_tag}.jsonl"
            ref_path = det_dir / f"{clip}_{ref_tag}.jsonl"
            if not test_path.exists() or not ref_path.exists():
                print(f"skip {clip} {test_tag} vs {ref_tag}: dump missing")
                continue
            test_dets, test_meta = _load(test_path)
            ref_dets, ref_meta = _load(ref_path)
            if test_meta.get("stride") != ref_meta.get("stride"):
                raise SystemExit(
                    f"{clip}: {test_tag} stride {test_meta.get('stride')} != "
                    f"{ref_tag} stride {ref_meta.get('stride')} — the dumps do not "
                    f"cover the same frames, so they are not comparable")

            comparison = compare_detections(test_dets, ref_dets, iou_threshold=args.iou)
            blocks.append({
                "clip": clip,
                "under_test": test_tag,
                "reference": ref_tag,
                "stride": test_meta.get("stride"),
                "frames_processed": test_meta.get("frames_processed"),
                "frame_size": test_meta.get("frame_size"),
                "conf_threshold": test_meta.get("conf_threshold"),
                "comparison": comparison.to_dict(),
            })

            for name in ("all",) + CATEGORIES:
                agg = (comparison.overall if name == "all"
                       else comparison.per_category.get(name))
                if agg is None:
                    continue
                rows.append({
                    "clip": clip,
                    "under_test": test_tag,
                    "reference": ref_tag,
                    "category": name,
                    "iou_threshold": args.iou,
                    "frames_compared": comparison.frames_compared,
                    "reference_boxes": agg.reference_boxes,
                    "test_boxes": agg.predicted_boxes,
                    "matched": agg.matched,
                    "missed_vs_reference": agg.missed,
                    "extra_vs_reference": agg.extra,
                    "recall_vs_reference": (
                        None if agg.recall is None else round(agg.recall, 4)),
                    "precision_vs_reference": (
                        None if agg.precision is None else round(agg.precision, 4)),
                    "f1": None if agg.f1 is None else round(agg.f1, 4),
                })
                if name == "all":
                    print(f"{clip:14s} {test_tag} vs {ref_tag}: "
                          f"recall {agg.recall if agg.recall is None else round(agg.recall,3)} "
                          f"precision "
                          f"{agg.precision if agg.precision is None else round(agg.precision,3)} "
                          f"({agg.matched}/{agg.reference_boxes} ref boxes matched)")

    csv_path = out_dir / "detection_gap.csv"
    if rows:
        with open(csv_path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    json_path = out_dir / "detection_gap.json"
    with open(json_path, "w") as f:
        json.dump({
            "method": (
                "Each model was run over the same subsampled frames of each clip at "
                "config.yaml's conf/iou thresholds (tools/dump_detections.py), and the "
                "two box sets were matched per frame, per category, by IoU >= "
                f"{args.iou} with one-to-one greedy assignment "
                "(src.evaluation.compare_detections)."),
            "caveat": (
                "The reference is a larger model's output, not human ground truth. "
                "recall_vs_reference is agreement with that model, not true recall; "
                "the yolov8s-vs-yolov8m row is the control for how much two models "
                "disagree in general."),
            "comparisons": blocks,
        }, f, indent=2)
    print(f"\nwrote {csv_path}\nwrote {json_path}")


if __name__ == "__main__":
    main()
