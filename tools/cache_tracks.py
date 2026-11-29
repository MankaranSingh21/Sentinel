"""
cache_tracks.py
Runs detection + tracking over a clip at full frame rate and dumps the
tracker output per frame to JSONL.

Why cache: tracking stability, threshold sensitivity and calibration
stability are all questions about the *same* tracked trajectories. Each
of them would otherwise need its own pass over the video, and CPU
inference over four clips is the expensive part of every measurement.
Caching the tracks once means the analysis that follows is free, exactly
reproducible, and inspectable by hand.

The dump is the tracker's output (post-ByteTrack), not raw detections —
that is what near_miss.py and calibration.py actually consume, so this is
the input to the stages being measured.

Usage:
    PYTHONPATH=. python3 -W ignore tools/cache_tracks.py \
        --source data/gangtok.mp4 \
        --out outputs/validation/tracks/gangtok_yolov8n.jsonl
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import yaml

from src.detector import VehicleDetector
from src.tracker import MultiObjectTracker


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--weights", default=None,
                    help="defaults to config.yaml's model.weights")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.config) as f:
        config = yaml.safe_load(f)
    weights = args.weights or config["model"]["weights"]

    detector = VehicleDetector(
        weights=weights,
        class_map=config["classes"],
        conf_threshold=config["model"]["conf_threshold"],
        iou_threshold=config["model"]["iou_threshold"],
        device=config["model"]["device"],
    )
    tracker = MultiObjectTracker(**config["tracker"])

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        raise RuntimeError(f"could not open {args.source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    frame_idx = 0
    rows = 0
    started = time.time()
    with open(out_path, "w") as out:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            tracked = tracker.update(detector.detect(frame))
            boxes = []
            for xyxy, tid, cid, conf in zip(tracked.xyxy, tracked.tracker_id,
                                            tracked.class_id, tracked.confidence):
                boxes.append([round(float(xyxy[0]), 2), round(float(xyxy[1]), 2),
                              round(float(xyxy[2]), 2), round(float(xyxy[3]), 2),
                              int(tid), int(cid), round(float(conf), 4)])
            rows += len(boxes)
            out.write(json.dumps({"frame": frame_idx, "tracks": boxes}) + "\n")
            frame_idx += 1
            if frame_idx % 100 == 0:
                print(f"  {Path(args.source).stem}: frame {frame_idx}, "
                      f"{frame_idx/max(time.time()-started,1e-6):.2f} fps", flush=True)
    cap.release()

    meta = {
        "source": args.source,
        "weights": weights,
        "frames": frame_idx,
        "track_rows": rows,
        "fps": fps,
        "frame_size": [width, height],
        "tracker": config["tracker"],
        "conf_threshold": config["model"]["conf_threshold"],
        "iou_threshold": config["model"]["iou_threshold"],
        "wall_seconds": round(time.time() - started, 1),
    }
    with open(str(out_path) + ".meta.json", "w") as f:
        json.dump(meta, f, indent=2)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
