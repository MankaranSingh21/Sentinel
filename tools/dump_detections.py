"""
dump_detections.py
Runs one detector over one clip and dumps its per-frame detections to
JSONL, so detector variants can be compared without re-decoding video
inside the comparison code.

Why a dump rather than an in-memory comparison: a larger model over four
clips is minutes of CPU, and the comparison itself gets re-run many times
while deciding what to report. Dumping once keeps the measurement
reproducible and the re-analysis free.

Usage:
    PYTHONPATH=. python3 -W ignore tools/dump_detections.py \
        --source data/shibuya.mp4 --weights yolov8s.pt --stride 5 \
        --out outputs/validation/detections/shibuya_yolov8s.jsonl

The stride is recorded in the sidecar meta JSON, because a comparison is
only valid between dumps taken on the *same* frames.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import yaml

from src.detector import VehicleDetector


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--weights", required=True)
    ap.add_argument("--stride", type=int, default=1,
                    help="process every Nth frame (1 = every frame)")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.config) as f:
        config = yaml.safe_load(f)

    # Same conf/iou/classes as the production pipeline: the point is to
    # compare models at the project's own operating point, not at each
    # model's best one.
    detector = VehicleDetector(
        weights=args.weights,
        class_map=config["classes"],
        conf_threshold=config["model"]["conf_threshold"],
        iou_threshold=config["model"]["iou_threshold"],
        device=config["model"]["device"],
    )

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        raise RuntimeError(f"could not open {args.source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    frame_idx = 0
    processed = 0
    boxes_total = 0
    started = time.time()
    with open(out_path, "w") as out:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if frame_idx % args.stride == 0:
                dets = detector.detect(frame)
                boxes_total += len(dets)
                out.write(json.dumps({
                    "frame": frame_idx,
                    "boxes": [[round(float(d.xyxy[0]), 2), round(float(d.xyxy[1]), 2),
                               round(float(d.xyxy[2]), 2), round(float(d.xyxy[3]), 2),
                               round(d.confidence, 4), d.category] for d in dets],
                }) + "\n")
                processed += 1
                if processed % 25 == 0:
                    print(f"  {args.weights} {Path(args.source).stem}: "
                          f"{processed} frames, {boxes_total} boxes, "
                          f"{processed/max(time.time()-started,1e-6):.2f} fps", flush=True)
            frame_idx += 1
    cap.release()

    meta = {
        "source": args.source,
        "weights": args.weights,
        "stride": args.stride,
        "frames_in_clip": frame_idx,
        "frames_processed": processed,
        "boxes": boxes_total,
        "fps": fps,
        "frame_size": [width, height],
        "conf_threshold": config["model"]["conf_threshold"],
        "iou_threshold": config["model"]["iou_threshold"],
        "device": config["model"]["device"],
        "wall_seconds": round(time.time() - started, 1),
    }
    with open(str(out_path) + ".meta.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
