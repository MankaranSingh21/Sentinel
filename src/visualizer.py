"""
visualizer.py
Draws bounding boxes, track IDs, zone outlines, a live density counter and
flagged near-miss pairs onto each frame, so the pipeline's output is a
watchable annotated video — the demoable artifact, not just numbers
scrolling in a terminal.
"""

from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import supervision as sv

from src.density import Zone
from src.near_miss import NearMissEvent

ID_TO_CATEGORY = {0: "vehicle", 1: "pedestrian", 2: "cyclist"}

ZONE_COLOR = (255, 190, 60)      # BGR — cool blue, stays readable over tarmac
ALERT_COLOR = (0, 0, 255)        # BGR — red
TEXT_COLOR = (255, 255, 255)
OUTLINE_COLOR = (0, 0, 0)


class Visualizer:
    def __init__(self, zones: Sequence[Zone] = (), highlight_frames: int = 15):
        self.box_annotator = sv.BoxAnnotator(thickness=2)
        self.label_annotator = sv.LabelAnnotator(text_scale=0.5, text_thickness=1)
        self.zones: List[Zone] = list(zones)
        self.highlight_frames = highlight_frames
        # (event, last frame index on which to keep drawing it)
        self._highlights: List[Tuple[NearMissEvent, int]] = []

    def draw(self, frame: np.ndarray, tracker_output: sv.Detections,
             density_snapshot=None, events: Optional[Sequence[NearMissEvent]] = None,
             frame_idx: int = 0) -> np.ndarray:
        labels = [
            f"{ID_TO_CATEGORY.get(int(cid), '?')} #{tid}"
            for cid, tid in zip(tracker_output.class_id, tracker_output.tracker_id)
        ]

        annotated = frame.copy()
        annotated = self._draw_zones(annotated)
        annotated = self.box_annotator.annotate(annotated, tracker_output)
        annotated = self.label_annotator.annotate(annotated, tracker_output, labels=labels)

        self._register(events, frame_idx)
        annotated = self._draw_highlights(annotated, tracker_output, frame_idx)

        if density_snapshot:
            annotated = self._draw_counts(annotated, density_snapshot)

        return annotated

    def _draw_zones(self, frame: np.ndarray) -> np.ndarray:
        for zone in self.zones:
            cv2.polylines(frame, [zone.polygon], isClosed=True, color=ZONE_COLOR,
                          thickness=2, lineType=cv2.LINE_AA)
            anchor = zone.polygon[zone.polygon[:, 1].argmin()]  # topmost vertex
            self._text(frame, zone.name, (int(anchor[0]) + 4, max(int(anchor[1]) - 8, 14)),
                       0.6, ZONE_COLOR)
        return frame

    def _register(self, events: Optional[Sequence[NearMissEvent]], frame_idx: int):
        for event in events or []:
            self._highlights.append((event, frame_idx + self.highlight_frames))
        self._highlights = [(e, exp) for e, exp in self._highlights if exp >= frame_idx]

    def _draw_highlights(self, frame: np.ndarray, tracker_output: sv.Detections,
                         frame_idx: int) -> np.ndarray:
        if not self._highlights:
            return frame

        # Follow the pair while they're still tracked; fall back to the
        # positions captured when the event fired once a track drops out.
        live: Dict[int, Tuple[float, float]] = {}
        for xyxy, tid in zip(tracker_output.xyxy, tracker_output.tracker_id):
            x1, y1, x2, y2 = xyxy
            live[int(tid)] = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

        for event, _ in self._highlights:
            p_vehicle = live.get(event.vehicle_id, event.vehicle_centroid)
            p_vru = live.get(event.vru_id, event.vru_centroid)
            pt_v = (int(p_vehicle[0]), int(p_vehicle[1]))
            pt_p = (int(p_vru[0]), int(p_vru[1]))

            # Drawn heavier than the class boxes, and dark-outlined, because the
            # default supervision palette also uses red — the alert has to stay
            # obvious when it lands on top of a red pedestrian box.
            cv2.line(frame, pt_v, pt_p, OUTLINE_COLOR, 6, cv2.LINE_AA)
            cv2.line(frame, pt_v, pt_p, ALERT_COLOR, 3, cv2.LINE_AA)
            for point in (pt_v, pt_p):
                cv2.circle(frame, point, 11, OUTLINE_COLOR, 4, cv2.LINE_AA)
                cv2.circle(frame, point, 11, ALERT_COLOR, 2, cv2.LINE_AA)
                cv2.circle(frame, point, 3, ALERT_COLOR, -1, cv2.LINE_AA)

            mid = ((pt_v[0] + pt_p[0]) // 2, (pt_v[1] + pt_p[1]) // 2)
            caption = f"NEAR MISS {event.distance_px:.0f}px / {event.ttc_seconds:.1f}s"
            self._text(frame, caption, (mid[0] + 14, mid[1] - 10), 0.6, ALERT_COLOR)

        return frame

    @staticmethod
    def _text(frame: np.ndarray, text: str, origin, scale: float, color):
        """putText with a dark halo, so captions stay readable over any footage."""
        cv2.putText(frame, text, origin, cv2.FONT_HERSHEY_SIMPLEX, scale,
                    OUTLINE_COLOR, 4, cv2.LINE_AA)
        cv2.putText(frame, text, origin, cv2.FONT_HERSHEY_SIMPLEX, scale,
                    color, 2, cv2.LINE_AA)

    def _draw_counts(self, frame: np.ndarray, density_snapshot) -> np.ndarray:
        y = 30
        for category, count in density_snapshot.counts.items():
            self._text(frame, f"{category}: {count}", (10, y), 0.7, TEXT_COLOR)
            y += 28

        for zone_name, counts in (density_snapshot.zone_counts or {}).items():
            summary = " ".join(f"{k[0].upper()}{v}" for k, v in counts.items())
            self._text(frame, f"[{zone_name}] {summary}", (10, y), 0.6, ZONE_COLOR)
            y += 26

        return frame
