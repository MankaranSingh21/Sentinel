"""
label_conflicts.py
Ground-truth labelling tool: step through a clip and mark the frame
ranges where a genuine vehicle <-> pedestrian/cyclist near-miss occurs,
and which two track IDs are involved.

Why this tool exists
--------------------
The project's conflict counts are unvalidated because no labels exist.
Nothing in `src/evaluation.py` can produce a precision or recall figure
without them, by design. This is the only way such a figure is allowed to
come into existence: a human watches the footage and says what is real.

Why it overlays the cached tracker output
-----------------------------------------
A label is only useful to the evaluator if it names the *same* track IDs
the pipeline used — otherwise pair identity cannot be checked and the
metrics degrade to time-only matching. So the tool draws the cached
tracker output (`tools/cache_tracks.py`) on top of the video with the IDs
visible, and the operator types the two IDs they can see. Labelling
without a track dump is still allowed (`--tracks` omitted); the labels
then carry no IDs, and `src/evaluation.py` records that identity was not
checked.

Keyboard controls
-----------------
    SPACE   play / pause
    .  or d   step one frame forward          ,  or a   step one frame back
    ]         jump forward 25 frames          [         jump back 25 frames
    }         jump forward 250 frames         {         jump back 250 frames
    +  / -    faster / slower playback
    m         mark the START of a conflict at the current frame
    n         mark the END   of a conflict at the current frame, then type
              the vehicle ID, the VRU ID, the VRU category and (optionally)
              a severity and a note in the terminal
    x         cancel a start mark you have not ended yet
    u         undo the last saved label
    s         save the labels JSON now (it is also saved on quit)
    q or ESC  save and quit

Everything typed goes into the terminal this was launched from, not the
video window: the window keeps showing the frame while you type.

Usage
-----
    PYTHONPATH=. python3 -W ignore tools/label_conflicts.py \
        --source data/yongedundas.mp4 \
        --tracks outputs/validation/tracks/yongedundas_yolov8n.jsonl \
        --out outputs/validation/labels/yongedundas_labels.json \
        --labeller "your name"

The output is consumed directly by `src.evaluation.load_labels` /
`evaluate_run`.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2

CATEGORY_NAMES = {0: "vehicle", 1: "pedestrian", 2: "cyclist"}
CATEGORY_COLOURS = {
    "vehicle": (60, 180, 255),
    "pedestrian": (90, 230, 120),
    "cyclist": (220, 140, 255),
}
JUMP_SMALL = 25
JUMP_LARGE = 250


@dataclass
class Label:
    start_frame: int
    end_frame: int
    vehicle_id: Optional[int] = None
    vru_id: Optional[int] = None
    vru_category: Optional[str] = None
    severity: Optional[str] = None
    notes: str = ""


@dataclass
class TrackFrame:
    """Cached tracker output for one frame."""
    boxes: List[Tuple[float, float, float, float, int, str]] = field(default_factory=list)


def load_tracks(path: Optional[str]) -> Dict[int, TrackFrame]:
    """Read a cache_tracks.py JSONL dump into {frame: TrackFrame}."""
    if not path:
        return {}
    out: Dict[int, TrackFrame] = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            tf = TrackFrame()
            for b in rec.get("tracks", []):
                tf.boxes.append((float(b[0]), float(b[1]), float(b[2]), float(b[3]),
                                 int(b[4]), CATEGORY_NAMES.get(int(b[5]), "unknown")))
            out[int(rec["frame"])] = tf
    return out


def ask(prompt: str, default: str = "") -> str:
    """Terminal prompt that never throws — an operator hitting ctrl-D or
    ctrl-C mid-label should lose that one label, not the session."""
    try:
        value = input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return default
    return value or default


def ask_int(prompt: str) -> Optional[int]:
    while True:
        raw = ask(prompt)
        if raw == "":
            return None
        try:
            return int(raw)
        except ValueError:
            print("  not a number — type an integer, or press Enter to leave it blank")


def draw_overlay(frame, frame_idx: int, total: int, tracks: Dict[int, TrackFrame],
                 labels: List[Label], pending_start: Optional[int],
                 playing: bool, speed: float):
    canvas = frame.copy()
    tf = tracks.get(frame_idx)
    if tf:
        for x1, y1, x2, y2, tid, category in tf.boxes:
            colour = CATEGORY_COLOURS.get(category, (200, 200, 200))
            cv2.rectangle(canvas, (int(x1), int(y1)), (int(x2), int(y2)), colour, 2)
            tag = f"{category[:3]} #{tid}"
            cv2.rectangle(canvas, (int(x1), int(y1) - 18),
                          (int(x1) + 9 * len(tag), int(y1)), colour, -1)
            cv2.putText(canvas, tag, (int(x1) + 2, int(y1) - 5),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)

    inside = [l for l in labels if l.start_frame <= frame_idx <= l.end_frame]
    status = [
        f"frame {frame_idx}/{max(total - 1, 0)}",
        "PLAY" if playing else "PAUSE",
        f"x{speed:g}",
        f"labels {len(labels)}",
    ]
    if pending_start is not None:
        status.append(f"MARKING from {pending_start} (n=end, x=cancel)")
    if inside:
        status.append("IN LABEL: " + ", ".join(
            f"{l.vehicle_id}/{l.vru_id}" for l in inside))
    if not tracks:
        status.append("no track overlay (--tracks omitted)")

    bar = " | ".join(status)
    cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 26), (20, 20, 20), -1)
    cv2.putText(canvas, bar, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                (240, 240, 240), 1, cv2.LINE_AA)
    if pending_start is not None:
        cv2.rectangle(canvas, (0, 0), (canvas.shape[1] - 1, canvas.shape[0] - 1),
                      (0, 0, 255), 3)
    # The help line sits over whatever the road happens to look like, so it
    # gets its own bar rather than relying on contrast with the footage.
    cv2.rectangle(canvas, (0, canvas.shape[0] - 24),
                  (canvas.shape[1], canvas.shape[0]), (20, 20, 20), -1)
    cv2.putText(canvas, "m start  n end  x cancel  u undo  s save  q quit",
                (8, canvas.shape[0] - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                (220, 220, 220), 1, cv2.LINE_AA)
    return canvas


def save(out_path: Path, labels: List[Label], meta: Dict[str, object]) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(meta)
    payload["saved_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    payload["n_conflicts"] = len(labels)
    payload["conflicts"] = [asdict(l) for l in sorted(labels, key=lambda l: l.start_frame)]
    # Write-then-rename so an interrupted save cannot destroy prior work.
    tmp = out_path.with_suffix(out_path.suffix + ".tmp")
    with open(tmp, "w") as f:
        json.dump(payload, f, indent=2)
    tmp.replace(out_path)
    print(f"  saved {len(labels)} labels -> {out_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="video file to label")
    ap.add_argument("--tracks", default=None,
                    help="cache_tracks.py JSONL, so track IDs are visible and labels "
                         "can name them")
    ap.add_argument("--out", required=True, help="labels JSON to write")
    ap.add_argument("--labeller", default="", help="who is labelling (recorded in the file)")
    ap.add_argument("--start-frame", type=int, default=0)
    ap.add_argument("--resume", action="store_true",
                    help="load labels already in --out and keep adding")
    args = ap.parse_args()

    cap = cv2.VideoCapture(args.source)
    if not cap.isOpened():
        raise SystemExit(f"could not open {args.source}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    tracks = load_tracks(args.tracks)
    out_path = Path(args.out)

    labels: List[Label] = []
    if args.resume and out_path.exists():
        with open(out_path) as f:
            for item in json.load(f).get("conflicts", []):
                labels.append(Label(**{k: item.get(k) for k in Label.__annotations__
                                       if k in item}))
        print(f"resumed with {len(labels)} existing labels")

    meta: Dict[str, object] = {
        "clip": Path(args.source).stem,
        "source": args.source,
        "fps": fps,
        "frames": total,
        "tracks_file": args.tracks or None,
        "labeller": args.labeller,
        "tool": "tools/label_conflicts.py",
        "definition": (
            "A conflict is an interaction in which a vehicle and a pedestrian or "
            "cyclist came close enough that one of them had to change speed or "
            "direction to avoid the other, or would have collided had neither. "
            "start_frame/end_frame bracket the interaction; vehicle_id/vru_id are "
            "the tracker IDs shown in the overlay."),
    }

    frame_idx = max(0, args.start_frame)
    if frame_idx:
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ok, frame = cap.read()
    if not ok:
        raise SystemExit("could not read the first frame")

    playing = False
    speed = 1.0
    pending_start: Optional[int] = None
    window = f"label_conflicts — {Path(args.source).name}"
    cv2.namedWindow(window, cv2.WINDOW_NORMAL)

    def seek(target: int) -> None:
        """Absolute seek. Used for every backward move: decoders cannot step
        back, so the only robust option is to re-seek and read."""
        nonlocal frame_idx, frame
        target = max(0, min(target, max(total - 1, 0)) if total > 0 else max(target, 0))
        cap.set(cv2.CAP_PROP_POS_FRAMES, target)
        got, img = cap.read()
        if got:
            frame_idx, frame = target, img

    print(__doc__)
    last_tick = time.time()
    while True:
        cv2.imshow(window, draw_overlay(frame, frame_idx, total, tracks, labels,
                                        pending_start, playing, speed))
        delay = max(1, int(1000 / (fps * speed))) if playing else 30
        key = cv2.waitKey(delay) & 0xFF

        if playing and key == 255:
            # advance only when a frame's worth of wall time has passed, so
            # playback speed means something
            if time.time() - last_tick >= 1.0 / (fps * speed):
                got, img = cap.read()
                if got:
                    frame_idx += 1
                    frame = img
                else:
                    playing = False
                last_tick = time.time()
            continue

        if key in (ord('q'), 27):
            break
        elif key == ord(' '):
            playing = not playing
            last_tick = time.time()
        elif key in (ord('.'), ord('d')):
            got, img = cap.read()
            if got:
                frame_idx += 1
                frame = img
        elif key in (ord(','), ord('a')):
            seek(frame_idx - 1)
        elif key == ord(']'):
            seek(frame_idx + JUMP_SMALL)
        elif key == ord('['):
            seek(frame_idx - JUMP_SMALL)
        elif key == ord('}'):
            seek(frame_idx + JUMP_LARGE)
        elif key == ord('{'):
            seek(frame_idx - JUMP_LARGE)
        elif key in (ord('+'), ord('=')):
            speed = min(speed * 2, 8.0)
        elif key in (ord('-'), ord('_')):
            speed = max(speed / 2, 0.125)
        elif key == ord('m'):
            pending_start = frame_idx
            print(f"  start marked at frame {frame_idx}")
        elif key == ord('x'):
            if pending_start is not None:
                print(f"  cancelled start mark at {pending_start}")
            pending_start = None
        elif key == ord('n'):
            if pending_start is None:
                print("  press m first to mark where the conflict starts")
                continue
            start, end = sorted((pending_start, frame_idx))
            print(f"\n  conflict frames {start}-{end} "
                  f"({start/fps:.2f}s-{end/fps:.2f}s)")
            visible = tracks.get(frame_idx)
            if visible:
                print("  IDs visible in this frame: " + ", ".join(
                    f"{c} #{t}" for *_b, t, c in visible.boxes))
            vehicle_id = ask_int("  vehicle track ID (Enter to skip): ")
            vru_id = ask_int("  pedestrian/cyclist track ID (Enter to skip): ")
            category = ask("  VRU category [pedestrian/cyclist] "
                           "(Enter for pedestrian): ", "pedestrian")
            severity = ask("  severity [minor/serious] (Enter to skip): ")
            notes = ask("  note (Enter to skip): ")
            labels.append(Label(start_frame=start, end_frame=end,
                                vehicle_id=vehicle_id, vru_id=vru_id,
                                vru_category=category or None,
                                severity=severity or None, notes=notes))
            pending_start = None
            print(f"  label {len(labels)} recorded\n")
            save(out_path, labels, meta)
        elif key == ord('u'):
            if labels:
                gone = labels.pop()
                print(f"  undid label {gone.start_frame}-{gone.end_frame}")
                save(out_path, labels, meta)
            else:
                print("  nothing to undo")
        elif key == ord('s'):
            save(out_path, labels, meta)

    cap.release()
    cv2.destroyAllWindows()
    save(out_path, labels, meta)


if __name__ == "__main__":
    main()
