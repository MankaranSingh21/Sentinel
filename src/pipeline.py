"""
pipeline.py
Entry point. Reads a video (file path or webcam index), runs
detection -> tracking -> density counting -> near-miss checking ->
visualization on every frame, writes an annotated output video, and logs
per-frame density and flagged near-miss events to CSVs for later analysis.

Usage:
    python -m src.pipeline --source data/sample_cctv.mp4 --output outputs/annotated.mp4
    python -m src.pipeline --source 0   # webcam, quick local test
"""

import argparse
import csv
import time
from pathlib import Path

import cv2
import yaml

from src.detector import VehicleDetector
from src.tracker import MultiObjectTracker
from src.calibration import GroundPlaneCalibrator
from src.density import DensityTracker, zones_from_config
from src.near_miss import NearMissTracker
from src.visualizer import Visualizer

CATEGORIES = ("vehicle", "pedestrian", "cyclist")

NEAR_MISS_COLUMNS = [
    "frame", "timestamp", "video_time_s", "vehicle_id", "vru_id", "vru_category",
    "distance_px", "ttc_seconds", "closing_px_per_frame",
    "distance_m", "closing_mps", "vehicle_speed_mps",
    "veh_x", "veh_y", "vru_x", "vru_y",
]


def load_config(path: str) -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


def density_columns(zone_names) -> list:
    """Global count columns, then one column per (zone, category)."""
    columns = ["frame", "timestamp", *CATEGORIES]
    for name in zone_names:
        columns.extend(f"{name}_{category}" for category in CATEGORIES)
    return columns


def density_row(frame_idx: int, elapsed: float, snapshot, zone_names) -> list:
    row = [frame_idx, round(elapsed, 2)]
    row.extend(snapshot.counts[category] for category in CATEGORIES)
    for name in zone_names:
        counts = snapshot.zone_counts.get(name, {})
        row.extend(counts.get(category, 0) for category in CATEGORIES)
    return row


def run(source: str, output_path: str, config_path: str, log_path: str,
        near_miss_log_path: str):
    config = load_config(config_path)

    detector = VehicleDetector(
        weights=config["model"]["weights"],
        class_map=config["classes"],
        conf_threshold=config["model"]["conf_threshold"],
        iou_threshold=config["model"]["iou_threshold"],
        device=config["model"]["device"],
    )
    tracker = MultiObjectTracker(**config["tracker"])

    zones = zones_from_config(config["density"].get("zones"))
    density_tracker = DensityTracker(
        window_seconds=config["density"]["window_seconds"], zones=zones
    )

    # source can be an int (webcam index) or a file path
    cap_source = int(source) if str(source).isdigit() else source
    cap = cv2.VideoCapture(cap_source)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video source: {source}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    # TTC is measured in frames internally, so the real source fps — not the
    # nominal one in config — is what converts it to seconds.
    near_miss_cfg = config["near_miss"]
    scope_names = near_miss_cfg.get("scope_zones") or []
    scope_zones = [z for z in zones if z.name in scope_names]
    if scope_names and not scope_zones:
        raise ValueError(
            f"near_miss.scope_zones names {scope_names} but no such zone is defined "
            f"in density.zones (have: {[z.name for z in zones] or 'none'})"
        )

    near_miss_tracker = NearMissTracker(
        history_len=near_miss_cfg.get("history_len", 15),
        distance_threshold_px=near_miss_cfg["distance_threshold_px"],
        ttc_threshold_seconds=near_miss_cfg["ttc_threshold_seconds"],
        cooldown_frames=near_miss_cfg["cooldown_frames"],
        fps=fps,
        velocity_window=near_miss_cfg.get("velocity_window", 5),
        min_vehicle_speed_px=near_miss_cfg.get("min_vehicle_speed_px", 0.0),
        require_approach=near_miss_cfg.get("require_approach", False),
        scope_zones=scope_zones,
    )

    # Self-calibration runs alongside the normal pass: it accumulates
    # pedestrian observations and, once the fit is good enough, hands the
    # near-miss tracker a metric ground plane mid-clip. No second decode,
    # no manual survey.
    calib_cfg = config.get("calibration") or {}
    calibrator = None
    if calib_cfg.get("enabled"):
        calibrator = GroundPlaneCalibrator(frame_size=(width, height), fps=fps)
    calib_after = int(calib_cfg.get("min_frames", 250))
    calib_retry = int(calib_cfg.get("retry_every", 100))
    ground_plane = None
    visualizer = Visualizer(
        zones=zones, highlight_frames=near_miss_cfg.get("highlight_frames", 15)
    )

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        output_path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height)
    )

    Path(log_path).parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "w", newline="")
    log_writer = csv.writer(log_file)
    zone_names = density_tracker.zone_names
    log_writer.writerow(density_columns(zone_names))

    Path(near_miss_log_path).parent.mkdir(parents=True, exist_ok=True)
    near_miss_file = open(near_miss_log_path, "w", newline="")
    near_miss_writer = csv.writer(near_miss_file)
    near_miss_writer.writerow(NEAR_MISS_COLUMNS)

    frame_idx = 0
    event_count = 0
    start = time.time()

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            elapsed = time.time() - start

            detections = detector.detect(frame)
            tracked = tracker.update(detections)
            snapshot = density_tracker.update(tracked)

            if calibrator is not None:
                calibrator.observe(tracked, frame_idx)
                if ground_plane is None and frame_idx >= calib_after \
                        and frame_idx % calib_retry == 0:
                    solved = calibrator.solve()
                    if solved is not None and solved.confidence != "low":
                        ground_plane = solved
                        near_miss_tracker.ground_plane = solved
                        near_miss_tracker.distance_threshold_m = \
                            calib_cfg.get("distance_threshold_m", 2.5)
                        print(f"  CALIBRATED @frame {frame_idx}: {solved.describe()}")
                        print(f"  switching to metric mode: "
                              f"{near_miss_tracker.distance_threshold_m} m / "
                              f"{near_miss_tracker.ttc_threshold_seconds} s")

            events = near_miss_tracker.update(tracked, frame_idx, timestamp=elapsed)

            annotated = visualizer.draw(frame, tracked, snapshot, events=events,
                                        frame_idx=frame_idx)
            writer.write(annotated)

            log_writer.writerow(density_row(frame_idx, elapsed, snapshot, zone_names))

            for event in events:
                near_miss_writer.writerow([
                    event.frame_idx,
                    round(event.timestamp, 2),
                    round(event.frame_idx / fps, 2),
                    event.vehicle_id,
                    event.vru_id,
                    event.vru_category,
                    round(event.distance_px, 1),
                    round(event.ttc_seconds, 2),
                    round(event.closing_speed_px_per_frame, 2),
                    "" if event.distance_m is None else round(event.distance_m, 2),
                    "" if event.closing_speed_mps is None else round(event.closing_speed_mps, 2),
                    "" if event.vehicle_speed_mps is None else round(event.vehicle_speed_mps, 2),
                    round(event.vehicle_centroid[0], 1), round(event.vehicle_centroid[1], 1),
                    round(event.vru_centroid[0], 1), round(event.vru_centroid[1], 1),
                ])
                print(f"  NEAR MISS @frame {event.frame_idx} "
                      f"({event.frame_idx / fps:.1f}s): vehicle #{event.vehicle_id} vs "
                      f"{event.vru_category} #{event.vru_id} — "
                      f"{event.distance_px:.0f}px, TTC {event.ttc_seconds:.2f}s")
            if events:
                event_count += len(events)
                near_miss_file.flush()  # so a long run can be tailed live

            frame_idx += 1
            if frame_idx % 30 == 0:
                print(f"frame {frame_idx} | {frame_idx / max(elapsed, 1e-6):.1f} fps | "
                      f"counts: {snapshot.counts} | near-misses: {event_count}")

    finally:
        cap.release()
        writer.release()
        log_file.close()
        near_miss_file.close()

    print(f"Done. Annotated video: {output_path} | Density log: {log_path}")
    print(f"Near-miss events flagged: {event_count} -> {near_miss_log_path}")
    if near_miss_tracker.rejections:
        print("Candidate pairs rejected, by reason:")
        for reason, n in sorted(near_miss_tracker.rejections.items(),
                                key=lambda kv: -kv[1]):
            print(f"  {reason:22s} {n:>9,}")
    if ground_plane is not None:
        print(f"Ground plane: {ground_plane.describe()}")
    elif calibrator is not None:
        print(f"Ground plane: not solved — {dict(calibrator.diagnostics)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Urban CCTV traffic CV pipeline")
    parser.add_argument("--source", required=True, help="Video file path or webcam index (0)")
    parser.add_argument("--output", default="outputs/annotated.mp4")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--log", default="outputs/density_log.csv")
    parser.add_argument("--near-miss-log", default="outputs/near_miss_log.csv")
    args = parser.parse_args()

    run(args.source, args.output, args.config, args.log, args.near_miss_log)
