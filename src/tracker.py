"""
tracker.py
Assigns persistent IDs to detections across frames using ByteTrack
(via the `supervision` library) so the same vehicle/pedestrian/cyclist
keeps one ID as it moves through the scene. This is what makes density
counting accurate (no double-counting the same car frame to frame) and
is the raw material near-miss detection needs (positions over time, per ID).
"""

from typing import List
import numpy as np
import supervision as sv

from src.detector import Detection

CATEGORY_TO_ID = {"vehicle": 0, "pedestrian": 1, "cyclist": 2}


class MultiObjectTracker:
    def __init__(self, track_thresh: float = 0.25, track_buffer: int = 30,
                 match_thresh: float = 0.8, frame_rate: int = 30):
        self.tracker = sv.ByteTrack(
            track_activation_threshold=track_thresh,
            lost_track_buffer=track_buffer,
            minimum_matching_threshold=match_thresh,
            frame_rate=frame_rate,
        )

    def update(self, detections: List[Detection]) -> sv.Detections:
        if not detections:
            sv_detections = sv.Detections.empty()
        else:
            xyxy = np.array([d.xyxy for d in detections])
            confidence = np.array([d.confidence for d in detections])
            class_id = np.array([CATEGORY_TO_ID[d.category] for d in detections])

            sv_detections = sv.Detections(
                xyxy=xyxy,
                confidence=confidence,
                class_id=class_id,
            )

        return self.tracker.update_with_detections(sv_detections)
