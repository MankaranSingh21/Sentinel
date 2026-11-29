"""
track_cache.py
Reader for the JSONL track dumps written by tools/cache_tracks.py.

Shared by every offline measurement so that "the tracks" means exactly
the same thing in each of them, and so a dump can be re-analysed without
re-running inference.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

import numpy as np

CATEGORY_NAMES = {0: "vehicle", 1: "pedestrian", 2: "cyclist"}


@dataclass
class FrameTracks:
    """One frame of tracker output, in the shape near_miss.py expects."""
    frame: int
    xyxy: np.ndarray
    tracker_id: np.ndarray
    class_id: np.ndarray
    confidence: np.ndarray

    def __len__(self) -> int:
        return len(self.tracker_id)


@dataclass
class TrackCache:
    path: Path
    frames: List[FrameTracks] = field(default_factory=list)
    meta: Dict[str, object] = field(default_factory=dict)

    @property
    def fps(self) -> float:
        value = self.meta.get("fps")
        return float(value) if value else 25.0

    @property
    def frame_size(self) -> Tuple[int, int]:
        size = self.meta.get("frame_size") or [0, 0]
        return (int(size[0]), int(size[1]))

    def __iter__(self) -> Iterator[FrameTracks]:
        return iter(self.frames)

    def __len__(self) -> int:
        return len(self.frames)


def load_track_cache(path: str) -> TrackCache:
    cache = TrackCache(path=Path(path))
    meta_path = Path(str(path) + ".meta.json")
    if meta_path.exists():
        with open(meta_path) as f:
            cache.meta = json.load(f)
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            rows = rec.get("tracks", [])
            if rows:
                arr = np.asarray([[r[0], r[1], r[2], r[3]] for r in rows], dtype=float)
                tid = np.asarray([int(r[4]) for r in rows])
                cid = np.asarray([int(r[5]) for r in rows])
                conf = np.asarray([float(r[6]) for r in rows], dtype=float)
            else:
                arr = np.zeros((0, 4), dtype=float)
                tid = np.zeros((0,), dtype=int)
                cid = np.zeros((0,), dtype=int)
                conf = np.zeros((0,), dtype=float)
            cache.frames.append(FrameTracks(int(rec["frame"]), arr, tid, cid, conf))
    return cache


def clip_name(path: str) -> str:
    """'…/shibuya_yolov8n.jsonl' -> 'shibuya'."""
    stem = Path(path).stem
    return stem.split("_")[0]
