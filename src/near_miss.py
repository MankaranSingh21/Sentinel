"""
near_miss.py
Keeps a short position history per track ID and, on top of it, flags
vehicle <-> vulnerable-road-user (pedestrian / cyclist) near-misses.

Per frame, every active vehicle track is checked pairwise against every
active pedestrian/cyclist track:
  - distance between the two centroids
  - closing speed: relative velocity projected onto the line joining them,
    so only the component actually shrinking the gap counts (a vehicle
    passing parallel to a pedestrian has ~zero closing speed)
  - time-to-collision: distance / closing speed
An event fires when distance AND TTC are both under the config thresholds.
A per-pair cooldown stops the same encounter re-firing every frame.

Two measurement modes
---------------------
*Pixel mode* (default) measures in the image plane. It needs no
calibration, but pixel distance is not ground distance: the same real gap
covers fewer pixels far up the road, so thresholds are specific to one
camera and one angle.

*Metric mode* is enabled by passing a `GroundPlane` from calibration.py
plus `distance_threshold_m`. Distances become metres and closing speeds
m/s, so a threshold means the same thing on every camera.

Three optional gates
--------------------
All default to off, so behaviour is unchanged unless asked for. Each
targets a false-positive class observed in real footage:

  `min_vehicle_speed_px`  a stationary vehicle is not a collision threat,
      but a pedestrian walking past traffic queued at a red light still
      produces non-zero *relative* velocity and therefore a finite TTC.
  `scope_zones`           restricts checking to calibrated ground, so a
      pedestrian on a distant footpath is not paired with a vehicle
      tens of metres away that happens to be nearby in pixels.
  `require_approach`      drops pairs whose separation is not actually
      shrinking over the velocity window, which suppresses events
      manufactured by bounding-box jitter.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Sequence, Tuple
import math

import numpy as np

ID_TO_CATEGORY = {0: "vehicle", 1: "pedestrian", 2: "cyclist"}
VRU_CATEGORIES = ("pedestrian", "cyclist")


@dataclass
class TrackPoint:
    frame_idx: int
    centroid: np.ndarray  # [x, y] box centre
    ground: np.ndarray    # [x, y] ground-contact point (bottom centre)
    category: str


@dataclass
class NearMissEvent:
    """One flagged vehicle/VRU encounter, at the frame it was flagged."""
    frame_idx: int
    timestamp: float
    vehicle_id: int
    vru_id: int
    vru_category: str            # "pedestrian" | "cyclist"
    distance_px: float
    ttc_seconds: float
    closing_speed_px_per_frame: float
    vehicle_centroid: Tuple[float, float]
    vru_centroid: Tuple[float, float]
    # populated in metric mode; None in pixel mode
    distance_m: Optional[float] = None
    closing_speed_mps: Optional[float] = None
    vehicle_speed_mps: Optional[float] = None


class NearMissTracker:
    def __init__(self, history_len: int = 15, distance_threshold_px: float = 80.0,
                 ttc_threshold_seconds: float = 1.5, cooldown_frames: int = 30,
                 fps: float = 30.0, velocity_window: int = 5,
                 min_vehicle_speed_px: float = 0.0,
                 scope_zones: Sequence = (),
                 require_approach: bool = False,
                 ground_plane=None,
                 distance_threshold_m: Optional[float] = None):
        self.history_len = history_len
        self.distance_threshold_px = distance_threshold_px
        self.ttc_threshold_seconds = ttc_threshold_seconds
        self.cooldown_frames = cooldown_frames
        self.fps = fps if fps and fps > 0 else 30.0
        self.velocity_window = velocity_window

        self.min_vehicle_speed_px = min_vehicle_speed_px
        self.scope_zones = list(scope_zones)
        self.require_approach = require_approach
        self.ground_plane = ground_plane
        self.distance_threshold_m = distance_threshold_m

        self.histories: Dict[int, Deque[TrackPoint]] = defaultdict(
            lambda: deque(maxlen=history_len)
        )
        self._last_flagged: Dict[Tuple[int, int], int] = {}

        # why each candidate pair was dropped — the raw material for tuning
        self.rejections: Dict[str, int] = defaultdict(int)

    @property
    def metric(self) -> bool:
        return self.ground_plane is not None and self.distance_threshold_m is not None

    def update(self, tracker_output, frame_idx: int,
               timestamp: Optional[float] = None) -> List[NearMissEvent]:
        """Record this frame's positions, then return any near-misses it triggered."""
        active: List[Tuple[int, str]] = []

        for xyxy, track_id, class_id in zip(
            tracker_output.xyxy, tracker_output.tracker_id, tracker_output.class_id
        ):
            x1, y1, x2, y2 = xyxy
            tid = int(track_id)
            category = ID_TO_CATEGORY.get(int(class_id), "unknown")
            self.histories[tid].append(TrackPoint(
                frame_idx=frame_idx,
                centroid=np.array([(x1+x2)/2, (y1+y2)/2], dtype=float),
                ground=np.array([(x1+x2)/2, y2], dtype=float),
                category=category,
            ))
            active.append((tid, category))

        return self._find_events(active, frame_idx, timestamp)

    # ── gates ───────────────────────────────────────────────────────────
    def _in_scope(self, track_id: int) -> bool:
        if not self.scope_zones:
            return True
        g = self.histories[track_id][-1].ground
        point = (float(g[0]), float(g[1]))
        return any(z.contains(point) for z in self.scope_zones)

    def _find_events(self, active: List[Tuple[int, str]], frame_idx: int,
                     timestamp: Optional[float]) -> List[NearMissEvent]:
        # Only tracks seen in THIS frame are eligible — a lost track's last
        # known centroid is stale and would produce phantom encounters.
        vehicles, vrus = [], []
        for tid, cat in active:
            if cat == "vehicle":
                vehicles.append(tid)
            elif cat in VRU_CATEGORIES:
                vrus.append((tid, cat))

        if self.scope_zones:
            before = len(vehicles) + len(vrus)
            vehicles = [t for t in vehicles if self._in_scope(t)]
            vrus = [(t, c) for t, c in vrus if self._in_scope(t)]
            self.rejections["out_of_scope"] += before - len(vehicles) - len(vrus)

        if not vehicles or not vrus:
            return []

        ts = timestamp if timestamp is not None else frame_idx/self.fps
        events: List[NearMissEvent] = []

        for vehicle_id in vehicles:
            hv = self.histories[vehicle_id][-1]
            v_pix = self.smoothed_velocity(vehicle_id)

            if self.min_vehicle_speed_px > 0 and \
               float(np.linalg.norm(v_pix)) < self.min_vehicle_speed_px:
                self.rejections["vehicle_stationary"] += len(vrus)
                continue

            for vru_id, vru_category in vrus:
                hp = self.histories[vru_id][-1]

                delta = hp.centroid - hv.centroid
                distance_px = float(np.linalg.norm(delta))

                if self.metric:
                    distance_m = self.ground_plane.ground_distance(hv.ground, hp.ground)
                    if distance_m is None:
                        self.rejections["above_horizon"] += 1
                        continue
                    if distance_m > self.distance_threshold_m:
                        self.rejections["too_far"] += 1
                        continue
                else:
                    distance_m = None
                    if distance_px > self.distance_threshold_px:
                        self.rejections["too_far"] += 1
                        continue

                if self.require_approach and not self._separation_shrinking(vehicle_id, vru_id):
                    self.rejections["not_approaching"] += 1
                    continue

                result = self._closing(vehicle_id, vru_id, hv, hp,
                                       delta, distance_px, distance_m, v_pix)
                if result is None:
                    self.rejections["separating"] += 1
                    continue
                ttc, closing_px, closing_mps = result

                if ttc > self.ttc_threshold_seconds:
                    self.rejections["ttc_above_threshold"] += 1
                    continue

                pair = (vehicle_id, vru_id)
                last = self._last_flagged.get(pair)
                if last is not None and frame_idx - last < self.cooldown_frames:
                    self.rejections["cooldown"] += 1
                    continue
                self._last_flagged[pair] = frame_idx

                events.append(NearMissEvent(
                    frame_idx=frame_idx, timestamp=ts,
                    vehicle_id=vehicle_id, vru_id=vru_id, vru_category=vru_category,
                    distance_px=distance_px, ttc_seconds=ttc,
                    closing_speed_px_per_frame=closing_px,
                    vehicle_centroid=(float(hv.centroid[0]), float(hv.centroid[1])),
                    vru_centroid=(float(hp.centroid[0]), float(hp.centroid[1])),
                    distance_m=distance_m,
                    closing_speed_mps=closing_mps,
                    vehicle_speed_mps=self.ground_speed(vehicle_id) if self.metric else None,
                ))

        return events

    def _closing(self, vehicle_id, vru_id, hv, hp, delta,
                 distance_px, distance_m, v_pix):
        """Returns (ttc_seconds, closing_px_per_frame, closing_mps) or None
        when the pair is separating."""
        if self.metric:
            gv, gp = self.ground_velocity(vehicle_id), self.ground_velocity(vru_id)
            a = self.ground_plane.to_ground(*hv.ground)
            b = self.ground_plane.to_ground(*hp.ground)
            if a is None or b is None or gv is None or gp is None:
                return None
            dx, dy = b[0]-a[0], b[1]-a[1]
            d = math.hypot(dx, dy)
            if d < 1e-6:
                return 0.0, 0.0, 0.0
            ux, uy = dx/d, dy/d
            closing_mps = -((gp[0]-gv[0])*ux + (gp[1]-gv[1])*uy)*self.fps
            if closing_mps <= 0:
                return None
            # The pixel figure is reported alongside the metric one and lands
            # in the same CSV column as pixel-mode runs, so it has to be the
            # same quantity: relative velocity PROJECTED onto the line joining
            # the pair. Reporting the unprojected magnitude here made one
            # committed column mean two different things depending on whether
            # calibration had solved — and overstated closing speed whenever
            # the pair had motion across the line of approach.
            rel_px = self.smoothed_velocity(vru_id) - v_pix
            if distance_px > 1e-6:
                closing_px = float(-(rel_px[0]*delta[0] + rel_px[1]*delta[1])/distance_px)
            else:
                closing_px = 0.0
            return d/closing_mps, closing_px, closing_mps

        if distance_px < 1e-6:
            return 0.0, 0.0, None
        ux, uy = delta[0]/distance_px, delta[1]/distance_px
        rel = self.smoothed_velocity(vru_id) - v_pix
        closing = float(-(rel[0]*ux + rel[1]*uy))
        if closing <= 0:
            return None
        return (distance_px/closing)/self.fps, closing, None

    def _separation_shrinking(self, a_id: int, b_id: int) -> bool:
        """Compare separation now with separation a window ago. Catches pairs
        whose instantaneous closing speed is an artefact of box jitter."""
        ha, hb = self.histories[a_id], self.histories[b_id]
        w = min(self.velocity_window, len(ha), len(hb))
        if w < 2:
            return True
        now = float(np.linalg.norm(ha[-1].centroid - hb[-1].centroid))
        then = float(np.linalg.norm(ha[-w].centroid - hb[-w].centroid))
        return now < then

    # ── velocity ────────────────────────────────────────────────────────
    def get_velocity(self, track_id: int) -> np.ndarray:
        """Rough per-frame velocity vector from the last two known positions."""
        hist = self.histories.get(track_id)
        if not hist or len(hist) < 2:
            return np.zeros(2)
        p_now, p_prev = hist[-1], hist[-2]
        dt = max(p_now.frame_idx - p_prev.frame_idx, 1)
        return (p_now.centroid - p_prev.centroid)/dt

    def smoothed_velocity(self, track_id: int, window: Optional[int] = None) -> np.ndarray:
        """Velocity over a longer baseline than get_velocity's two frames.

        A 2-frame difference on a jittery box is dominated by detection
        noise, which makes TTC swing wildly; measuring across
        ~`velocity_window` frames damps that down without real lag.
        """
        hist = self.histories.get(track_id)
        if not hist or len(hist) < 2:
            return np.zeros(2)
        w = window or self.velocity_window
        p_now = hist[-1]
        p_then = hist[max(0, len(hist)-w)]
        dt = p_now.frame_idx - p_then.frame_idx
        if dt <= 0:
            return self.get_velocity(track_id)
        return (p_now.centroid - p_then.centroid)/dt

    def ground_velocity(self, track_id: int,
                        window: Optional[int] = None) -> Optional[np.ndarray]:
        """Ground-plane velocity in metres per frame."""
        if self.ground_plane is None:
            return None
        hist = self.histories.get(track_id)
        if not hist or len(hist) < 2:
            return np.zeros(2)
        w = window or self.velocity_window
        p_now, p_then = hist[-1], hist[max(0, len(hist)-w)]
        dt = p_now.frame_idx - p_then.frame_idx
        if dt <= 0:
            return np.zeros(2)
        a = self.ground_plane.to_ground(*p_then.ground)
        b = self.ground_plane.to_ground(*p_now.ground)
        if a is None or b is None:
            return None
        return np.array([(b[0]-a[0])/dt, (b[1]-a[1])/dt])

    def ground_speed(self, track_id: int) -> Optional[float]:
        """Speed over the ground in m/s."""
        v = self.ground_velocity(track_id)
        if v is None:
            return None
        return float(np.linalg.norm(v))*self.fps
