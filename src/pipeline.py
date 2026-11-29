"""
pipeline.py
Entry point. Reads a video source, runs detection -> tracking -> density
counting -> near-miss checking -> visualization on every frame it processes,
optionally writes an annotated output video, and logs per-frame density and
flagged near-miss events to CSVs for later analysis.

`--source` accepts four forms, all handled by src/sources.py:

    data/sample_cctv.mp4                         a local file
    0                                            a webcam index
    rtsp://user:pass@10.0.0.9:554/Streaming/...  an RTSP camera (the CCTV case)
    http://10.0.0.9/mjpg/video.mjpg              an MJPEG or HLS stream

File and live sources are deliberately not treated alike. A file is processed
frame by frame to the end, exactly as before. A live source is a clock: frames
that pile up while inference is busy are dropped so the system stays current
instead of falling further behind for as long as it runs (see
src/sources.py for the full policy), the connection is re-established with
backoff when it drops, and the run can be bounded with `--max-frames` /
`--duration`.

Long runs end cleanly: SIGINT and SIGTERM finish the frame in flight, flush
and close both CSVs and the video writer, print the summary and exit 0, so no
output file is left truncated.

Usage:
    python -m src.pipeline --source data/sample_cctv.mp4 --output outputs/annotated.mp4
    python -m src.pipeline --source 0                       # webcam, quick local test
    python -m src.pipeline --source rtsp://cam/stream1 --duration 3600
"""

import argparse
import csv
import json
import logging
import signal
import sys
import threading
import time
from pathlib import Path

import cv2
import yaml

from src.detector import VehicleDetector
from src.tracker import MultiObjectTracker
from src.calibration import GroundPlaneCalibrator
from src.density import DensityTracker, zones_from_config
from src.near_miss import NearMissTracker
from src.sources import RetryPolicy, SourceOptions, VideoSource
from src.visualizer import Visualizer

CATEGORIES = ("vehicle", "pedestrian", "cyclist")

NEAR_MISS_COLUMNS = [
    "frame", "timestamp", "video_time_s", "vehicle_id", "vru_id", "vru_category",
    "distance_px", "ttc_seconds", "closing_px_per_frame",
    "distance_m", "closing_mps", "vehicle_speed_mps",
    "veh_x", "veh_y", "vru_x", "vru_y",
]

#: How often the density CSV is flushed on a live run. The near-miss log
#: already flushes on every event; density writes one row per frame, so without
#: this a run killed between buffer flushes loses up to ~8 KB of rows and ends
#: with a half-written final line.
DENSITY_FLUSH_EVERY = 30

#: Set by the SIGINT/SIGTERM handler. The frame loop checks it and leaves
#: through the normal exit path so every file gets closed properly.
_shutdown = threading.Event()

log = logging.getLogger("sentinel.pipeline")


def load_config(path: str) -> dict:
    with open(path, "r") as f:
        return yaml.safe_load(f)


def install_signal_handlers() -> None:
    """Turn SIGINT/SIGTERM into a request to stop, not an abort.

    A live deployment runs for hours and is stopped by whatever supervises it,
    so the common way for this process to end is a signal — which means the
    signal path, not the EOF path, is what has to leave valid CSVs behind.
    A second signal restores the default disposition, so an operator who wants
    out immediately still gets out.
    """

    def handler(signum, _frame):
        name = signal.Signals(signum).name
        if _shutdown.is_set():
            print(f"\n{name} again — aborting without flushing.", flush=True)
            signal.signal(signum, signal.SIG_DFL)
            raise KeyboardInterrupt
        _shutdown.set()
        print(f"\n{name} received — finishing this frame, flushing logs…",
              flush=True)

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, handler)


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
        near_miss_log_path: str, max_frames=None, duration=None,
        write_video=None, source_options: SourceOptions = None):
    config = load_config(config_path)

    video_source = VideoSource(source, source_options)
    info = video_source.open()
    fps = info.fps
    width, height = info.width, info.height
    print(f"Source: {info.describe()}")

    # Writing an annotated video is the right default for a clip and the wrong
    # one for a camera: a live feed has no end, so the file grows without
    # bound, and because stale frames are dropped the result plays back faster
    # than real time. Live therefore defaults to no video; `--video` overrides.
    if write_video is None:
        write_video = not info.is_live
    if info.is_live and write_video:
        print("  note: annotated video enabled on a live source — the file "
              "grows without bound and plays fast wherever frames were dropped")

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
    calibrated_at = None
    visualizer = Visualizer(
        zones=zones, highlight_frames=near_miss_cfg.get("highlight_frames", 15)
    )

    writer = None
    if write_video:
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

    # `frame_idx` is the source's own frame index: on a live feed it skips over
    # dropped frames, which is what keeps per-frame velocities and
    # frame-to-seconds conversions true. `processed` counts frames this process
    # actually ran, and drives anything cadence-based. On a file they are equal.
    frame_idx = 0
    processed = 0
    event_count = 0
    stop_reason = "end of source"
    start = time.time()

    try:
        for frame_idx, frame in video_source:
            if _shutdown.is_set():
                stop_reason = "signal"
                break

            elapsed = time.time() - start

            if max_frames is not None and processed >= max_frames:
                stop_reason = f"--max-frames {max_frames} reached"
                break
            if duration is not None:
                # Wall clock is the meaningful limit on a live feed; video time
                # is the meaningful one on a file.
                spent = elapsed if info.is_live else frame_idx / fps
                if spent >= duration:
                    stop_reason = f"--duration {duration}s reached"
                    break

            detections = detector.detect(frame)
            tracked = tracker.update(detections)
            snapshot = density_tracker.update(tracked)

            if calibrator is not None:
                calibrator.observe(tracked, frame_idx)
                if ground_plane is None and frame_idx >= calib_after \
                        and processed % calib_retry == 0:
                    solved = calibrator.solve()
                    if solved is not None and solved.confidence != "low":
                        ground_plane = solved
                        calibrated_at = frame_idx
                        near_miss_tracker.ground_plane = solved
                        near_miss_tracker.distance_threshold_m = \
                            calib_cfg.get("distance_threshold_m", 2.5)
                        print(f"  CALIBRATED @frame {frame_idx}: {solved.describe()}")
                        print(f"  switching to metric mode: "
                              f"{near_miss_tracker.distance_threshold_m} m / "
                              f"{near_miss_tracker.ttc_threshold_seconds} s")

            events = near_miss_tracker.update(tracked, frame_idx, timestamp=elapsed)

            if writer is not None:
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

            processed += 1
            if info.is_live and processed % DENSITY_FLUSH_EVERY == 0:
                log_file.flush()
            if processed % 30 == 0:
                line = (f"frame {processed} | "
                        f"{processed / max(elapsed, 1e-6):.1f} fps | "
                        f"counts: {snapshot.counts} | near-misses: {event_count}")
                if info.is_live:
                    stats = video_source.stats
                    line += (f" | dropped {stats.frames_dropped}"
                             f" | reconnects {stats.reconnects}")
                print(line)

    except KeyboardInterrupt:
        # Only reachable on a second signal; the first sets the flag instead.
        stop_reason = "aborted"
    finally:
        # Order matters: stop pulling frames, then make every output durable.
        video_source.close()
        if writer is not None:
            writer.release()
        log_file.flush()
        log_file.close()
        near_miss_file.flush()
        near_miss_file.close()

    if video_source.end_reason and stop_reason == "end of source":
        stop_reason = video_source.end_reason

    wall = time.time() - start
    print(f"Done ({stop_reason}). {processed} frames in {wall:.1f}s "
          f"({processed / max(wall, 1e-6):.1f} fps)")
    if write_video:
        print(f"Annotated video: {output_path}")
    print(f"Density log: {log_path}")
    print(f"Near-miss events flagged: {event_count} -> {near_miss_log_path}")
    if info.is_live:
        print(f"Source: {video_source.stats.describe()}")
    if near_miss_tracker.rejections:
        print("Candidate pairs rejected, by reason:")
        for reason, n in sorted(near_miss_tracker.rejections.items(),
                                key=lambda kv: -kv[1]):
            print(f"  {reason:22s} {n:>9,}")
    if ground_plane is not None:
        print(f"Ground plane: {ground_plane.describe()}")
    elif calibrator is not None:
        print(f"Ground plane: not solved — {dict(calibrator.diagnostics)}")

    # Calibration and rejection counts were previously only printed, so the
    # only way to recover them was to scrape a console log — which is how the
    # published report came to depend on a scratch file that was later lost.
    # Writing them beside the CSVs makes a run self-describing.
    run_record = {
        "source": str(source),
        "frames": processed,
        "events": event_count,
        "stop_reason": stop_reason,
        "fps": fps,
        "frame_size": [width, height],
        "config": config_path,
        "rejections": dict(near_miss_tracker.rejections),
        "calibration": ({
            "solved": True,
            "horizon_y": ground_plane.horizon_y,
            "camera_height_m": round(ground_plane.camera_height_m, 2),
            "focal_px": round(ground_plane.focal_px, 1),
            "focal_source": ground_plane.focal_source,
            "people": ground_plane.distinct_tracks,
            "samples": ground_plane.samples,
            "r2": round(ground_plane.height_fit_r2, 3),
            "confidence": ground_plane.confidence,
            "frame": calibrated_at,
        } if ground_plane is not None else None),
        "diagnostics": (dict(calibrator.diagnostics)
                        if ground_plane is None and calibrator is not None else {}),
    }
    record_path = Path(near_miss_log_path).with_name(
        Path(near_miss_log_path).stem.replace("_nearmiss", "") + "_run.json")
    record_path.write_text(json.dumps(run_record, indent=1))
    print(f"Run record: {record_path}")

    return {"frames": processed, "events": event_count, "stop_reason": stop_reason}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Urban CCTV traffic CV pipeline")
    parser.add_argument("--source", required=True,
                        help="Video file path, webcam index (0), rtsp:// URL "
                             "or http(s):// stream URL")
    parser.add_argument("--output", default="outputs/annotated.mp4")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--log", default="outputs/density_log.csv")
    parser.add_argument("--near-miss-log", default="outputs/near_miss_log.csv")

    parser.add_argument("--max-frames", type=int, default=None,
                        help="Stop after processing this many frames")
    parser.add_argument("--duration", type=float, default=None,
                        help="Stop after this many seconds — wall clock on a "
                             "live source, video time on a file")

    video = parser.add_mutually_exclusive_group()
    video.add_argument("--no-video", dest="write_video", action="store_false",
                       default=None, help="Skip the annotated video (default "
                                          "for live sources)")
    video.add_argument("--video", dest="write_video", action="store_true",
                       default=None, help="Force the annotated video on, "
                                          "including for a live source")

    parser.add_argument("--reconnect-attempts", type=int, default=None,
                        help="Live sources: consecutive reconnect attempts "
                             "before giving up (default 10)")
    parser.add_argument("--open-timeout", type=float, default=None,
                        help="Live sources: seconds to wait for a connection")
    parser.add_argument("--read-timeout", type=float, default=None,
                        help="Live sources: seconds to wait for a frame before "
                             "treating the connection as dropped")
    parser.add_argument("--rtsp-transport", choices=("tcp", "udp"), default=None,
                        help="RTSP transport (default tcp — UDP loses packets "
                             "under load and smears frames, which detection "
                             "reads as motion)")
    parser.add_argument("--stall-timeout", type=float, default=None,
                        help="Live sources: seconds without any frame before "
                             "the source is declared dead and the run ends")
    parser.add_argument("--simulate-live", action="store_true",
                        help="Treat the source as live even if it is a file: "
                             "stale frames are dropped and EOF is handled as a "
                             "dropped connection, so the clip loops. Exercises "
                             "the live code path without a camera")
    parser.add_argument("--quiet-sources", action="store_true",
                        help="Suppress source-level log lines (reconnects etc.)")
    args = parser.parse_args()

    # Only this project's loggers are turned up: raising the root logger to
    # INFO would also unmute the model and decoder libraries, which say a lot.
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("sentinel").setLevel(
        logging.WARNING if args.quiet_sources else logging.INFO
    )

    defaults = SourceOptions()
    retry = RetryPolicy(
        max_attempts=args.reconnect_attempts
        if args.reconnect_attempts is not None else defaults.retry.max_attempts,
    )
    source_options = SourceOptions(
        open_timeout_s=args.open_timeout
        if args.open_timeout is not None else defaults.open_timeout_s,
        read_timeout_s=args.read_timeout
        if args.read_timeout is not None else defaults.read_timeout_s,
        stall_timeout_s=args.stall_timeout
        if args.stall_timeout is not None else defaults.stall_timeout_s,
        retry=retry,
        rtsp_transport=args.rtsp_transport or defaults.rtsp_transport,
        force_live=True if args.simulate_live else None,
    )

    install_signal_handlers()
    try:
        summary = run(args.source, args.output, args.config, args.log,
                      args.near_miss_log, max_frames=args.max_frames,
                      duration=args.duration, write_video=args.write_video,
                      source_options=source_options)
    except KeyboardInterrupt:
        # Second signal during shutdown: the finally block has already run.
        sys.exit(130)
    sys.exit(0)
