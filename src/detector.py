"""
detector.py
Wraps an Ultralytics YOLOv8 model and maps its COCO-class detections
onto the three categories this project cares about: vehicle, pedestrian,
cyclist. Anything else YOLO detects (traffic lights, benches, etc.) is
dropped at this layer so nothing downstream needs to know COCO exists.
"""

from dataclasses import dataclass
from typing import List
import numpy as np
from ultralytics import YOLO


@dataclass
class Detection:
    xyxy: np.ndarray       # [x1, y1, x2, y2] in pixel coords
    confidence: float
    class_name: str        # raw COCO name, e.g. "car"
    category: str          # mapped category: "vehicle" | "pedestrian" | "cyclist"


class VehicleDetector:
    """Thin wrapper around YOLOv8 that filters + relabels detections
    into the vehicle / pedestrian / cyclist taxonomy this project needs.
    """

    def __init__(self, weights: str, class_map: dict, conf_threshold: float = 0.35,
                 iou_threshold: float = 0.5, device: str = "cpu"):
        self.model = YOLO(weights)
        self.conf_threshold = conf_threshold
        self.iou_threshold = iou_threshold
        self.device = device

        # Flip {"vehicle": ["car","truck",...]} into {"car": "vehicle", ...}
        self.name_to_category = {}
        for category, names in class_map.items():
            for name in names:
                self.name_to_category[name] = category

    def detect(self, frame: np.ndarray) -> List[Detection]:
        results = self.model.predict(
            frame,
            conf=self.conf_threshold,
            iou=self.iou_threshold,
            device=self.device,
            verbose=False,
        )[0]

        detections = []
        for box in results.boxes:
            class_name = self.model.names[int(box.cls[0])]
            category = self.name_to_category.get(class_name)
            if category is None:
                continue  # not vehicle/pedestrian/cyclist — skip

            detections.append(
                Detection(
                    xyxy=box.xyxy[0].cpu().numpy(),
                    confidence=float(box.conf[0]),
                    class_name=class_name,
                    category=category,
                )
            )
        return detections
