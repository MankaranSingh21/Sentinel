"""
density.py
Counts currently-active tracked objects per category and keeps a
rolling-window average. Ships two views of the same frame:
  - global counts (whole frame)
  - per-zone counts, for the named polygon ROIs defined in config.yaml
    (e.g. a road segment vs. a crosswalk), so density can be read per
    road feature rather than just "everything the camera can see".
A track belongs to a zone when its bounding-box centroid falls inside
that zone's polygon; zones may overlap, and a track can count toward
more than one.
"""

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple
import time

import cv2
import numpy as np

ID_TO_CATEGORY = {0: "vehicle", 1: "pedestrian", 2: "cyclist"}


def _empty_counts() -> Dict[str, int]:
    return {"vehicle": 0, "pedestrian": 0, "cyclist": 0}


def centroid_of(xyxy: Sequence[float]) -> Tuple[float, float]:
    """Bounding-box centre. Shared with near_miss.py's notion of position so
    zone membership and near-miss geometry never disagree about where a
    track 'is'."""
    x1, y1, x2, y2 = xyxy
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


@dataclass
class Zone:
    """A named polygon ROI. `polygon` is (N, 2) int32, as cv2 wants it."""
    name: str
    polygon: np.ndarray

    def contains(self, point: Tuple[float, float]) -> bool:
        # measureDist=False -> returns +1 inside, 0 on the edge, -1 outside.
        return cv2.pointPolygonTest(self.polygon, (float(point[0]), float(point[1])), False) >= 0


def zones_from_config(zone_config) -> List[Zone]:
    """Build Zones from the `density.zones` block in config.yaml:

        zones:
          - name: crosswalk
            points: [[x, y], [x, y], ...]

    An empty/missing block just means "global counts only".
    """
    zones: List[Zone] = []
    for entry in zone_config or []:
        points = np.array(entry["points"], dtype=np.int32)
        if points.ndim != 2 or points.shape[0] < 3 or points.shape[1] != 2:
            raise ValueError(
                f"Zone {entry.get('name', '<unnamed>')!r} needs at least 3 [x, y] points, "
                f"got array of shape {points.shape}"
            )
        zones.append(Zone(name=entry["name"], polygon=points))
    return zones


@dataclass
class DensitySnapshot:
    timestamp: float
    counts: Dict[str, int]
    # zone name -> per-category counts inside that zone
    zone_counts: Dict[str, Dict[str, int]] = field(default_factory=dict)


class DensityTracker:
    def __init__(self, window_seconds: int = 60, zones: Sequence[Zone] = ()):
        self.window_seconds = window_seconds
        self.zones: List[Zone] = list(zones)
        self.history: deque = deque()

    @property
    def zone_names(self) -> List[str]:
        return [z.name for z in self.zones]

    def update(self, tracker_output) -> DensitySnapshot:
        counts = _empty_counts()
        zone_counts = {z.name: _empty_counts() for z in self.zones}

        for xyxy, class_id in zip(tracker_output.xyxy, tracker_output.class_id):
            category = ID_TO_CATEGORY.get(int(class_id))
            if not category:
                continue
            counts[category] += 1

            if self.zones:
                point = centroid_of(xyxy)
                for zone in self.zones:
                    if zone.contains(point):
                        zone_counts[zone.name][category] += 1

        snapshot = DensitySnapshot(
            timestamp=time.time(), counts=counts, zone_counts=zone_counts
        )
        self.history.append(snapshot)
        self._trim_old()
        return snapshot

    def _trim_old(self):
        cutoff = time.time() - self.window_seconds
        while self.history and self.history[0].timestamp < cutoff:
            self.history.popleft()

    def rolling_average(self) -> Dict[str, float]:
        if not self.history:
            return {"vehicle": 0.0, "pedestrian": 0.0, "cyclist": 0.0}
        totals = {"vehicle": 0, "pedestrian": 0, "cyclist": 0}
        for snap in self.history:
            for k, v in snap.counts.items():
                totals[k] += v
        n = len(self.history)
        return {k: v / n for k, v in totals.items()}
