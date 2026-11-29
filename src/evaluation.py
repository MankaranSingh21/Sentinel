"""
evaluation.py
Measurement apparatus for the pipeline's claims.

Why this module exists
----------------------
Every safety number this project produces is currently unvalidated: there
is no ground truth for the four evaluation clips, so the conflict
detector's precision and recall are *unknown*. README.md and
METHODOLOGY.md say so honestly, but "unknown" is the gap that stops the
system being usable for anything but triage.

This module is deliberately only the *apparatus*. It computes nothing out
of thin air: given human labels it reports precision/recall, and given no
labels it reports nothing at all. `tools/label_conflicts.py` is the other
half — it is how the labels get made.

Two kinds of comparison live here, because the pipeline has two stages
whose errors are different in kind:

1. **Event level** (`match_conflict_events`) — did the detector flag the
   encounters a human considers genuine conflicts? An event is a point in
   time attached to a *pair* of road users, so matching needs both a
   temporal tolerance and a pair identity check (see the matching rule
   below).

2. **Detection level** (`compare_detections`) — are the boxes the
   detector produces the boxes some reference produces? This is used to
   quantify what the small model misses relative to a larger one. Note
   the honest framing: a larger model's output is a *reference*, not
   ground truth, so the numbers it yields are agreement rates, not true
   recall. The function is named and documented accordingly.

The matching rule for events
----------------------------
A predicted event matches a labelled conflict episode when:

  * **Temporal overlap with tolerance.** The label is an *interval*
    `[start_frame, end_frame]` because a conflict is an episode, not an
    instant: the operator marks when the encounter begins and ends. The
    prediction is a single frame (the pipeline fires once per pair, with a
    cooldown). A prediction matches when its frame falls inside the label
    interval widened by `tolerance_frames` at both ends. Widening is
    necessary, not generous: the detector fires on the first frame where
    distance and TTC both cross threshold, which can legitimately be a
    few frames before a human notices the encounter starting. The same
    encounter flagged four frames early is a true positive, not a miss.

  * **Pair identity.** The same frame can contain several independent
    encounters, so a prediction about car #7 and pedestrian #12 must not
    be credited to a label about car #3 and cyclist #30. When the label
    carries track IDs, both must match. Labels may legitimately omit IDs
    (an operator working from the raw video without ID overlays); in that
    case identity is not checked, and `pair_identity_checked` on the
    result records that the metrics are weaker than they look.

  * **One-to-one.** Each label can be satisfied by at most one
    prediction and each prediction can satisfy at most one label.
    Assignment is greedy by temporal distance, which is optimal here
    because candidate sets per label are tiny and non-crossing in time.

Repeat firings of an encounter already matched are *duplicates*. They are
counted and reported separately rather than silently dropped, because
whether they are false positives is a reporting-policy question, not a
detection-quality question: the pipeline's cooldown is supposed to
collapse them. `count_duplicates_as_false_positives` makes the choice
explicit; the default (False) measures detection quality, and the
duplicate count is always carried in the result so the other reading is
available.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
import csv
import json
import math

import numpy as np

# 0.6 s at 25 fps. Chosen because it is roughly the human reaction-time
# scale: an operator marking the start of an encounter cannot be expected
# to agree with a threshold crossing to better than about half a second.
DEFAULT_TOLERANCE_FRAMES = 15

# Standard object-detection operating point. 0.5 is used so numbers are
# comparable with published detection benchmarks.
DEFAULT_IOU_THRESHOLD = 0.5


# ── data carriers ───────────────────────────────────────────────────────
@dataclass(frozen=True)
class LabelledConflict:
    """One human-marked conflict episode.

    `vehicle_id` / `vru_id` are tracker IDs *from the run being
    evaluated*. They are optional: a label with no IDs still constrains
    time, which is better than no label, and the matcher degrades
    gracefully rather than refusing to work.
    """
    start_frame: int
    end_frame: int
    vehicle_id: Optional[int] = None
    vru_id: Optional[int] = None
    vru_category: Optional[str] = None
    severity: Optional[str] = None
    notes: str = ""

    def __post_init__(self) -> None:
        # Operators mark ranges in whatever order they scrubbed the video;
        # a reversed range is a UI artefact, not an error worth refusing.
        if self.end_frame < self.start_frame:
            lo, hi = self.end_frame, self.start_frame
            object.__setattr__(self, "start_frame", lo)
            object.__setattr__(self, "end_frame", hi)

    def contains(self, frame: int, tolerance_frames: int = 0) -> bool:
        return (self.start_frame - tolerance_frames
                <= frame
                <= self.end_frame + tolerance_frames)

    def distance_to(self, frame: int) -> int:
        """Frames from `frame` to the interval; 0 when inside it."""
        if frame < self.start_frame:
            return self.start_frame - frame
        if frame > self.end_frame:
            return frame - self.end_frame
        return 0


@dataclass(frozen=True)
class PredictedConflict:
    """One event the pipeline flagged (one row of a *_nearmiss.csv)."""
    frame: int
    vehicle_id: Optional[int] = None
    vru_id: Optional[int] = None
    vru_category: Optional[str] = None
    ttc_seconds: Optional[float] = None
    distance_px: Optional[float] = None
    distance_m: Optional[float] = None


@dataclass(frozen=True)
class BoxDetection:
    """One detection box, for detection-level comparison."""
    frame: int
    xyxy: Tuple[float, float, float, float]
    category: str
    confidence: float = 1.0

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.xyxy
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


# ── event-level matching ────────────────────────────────────────────────
@dataclass
class EventMatching:
    """Outcome of matching predicted events against labelled episodes."""
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0
    duplicate_predictions: int = 0
    matches: List[Tuple[int, int]] = field(default_factory=list)  # (pred_i, label_i)
    unmatched_prediction_indices: List[int] = field(default_factory=list)
    unmatched_label_indices: List[int] = field(default_factory=list)
    tolerance_frames: int = DEFAULT_TOLERANCE_FRAMES
    pair_identity_checked: bool = True
    n_predictions: int = 0
    n_labels: int = 0

    @property
    def precision(self) -> Optional[float]:
        """None — not zero — when nothing was predicted. A detector that
        fired on nothing has undefined precision, and reporting 0.0 would
        be a claim the data does not support."""
        denom = self.true_positives + self.false_positives
        return self.true_positives / denom if denom else None

    @property
    def recall(self) -> Optional[float]:
        denom = self.true_positives + self.false_negatives
        return self.true_positives / denom if denom else None

    @property
    def f1(self) -> Optional[float]:
        p, r = self.precision, self.recall
        if p is None or r is None or (p + r) == 0:
            return None
        return 2 * p * r / (p + r)

    def to_dict(self) -> Dict[str, object]:
        return {
            "n_predictions": self.n_predictions,
            "n_labels": self.n_labels,
            "true_positives": self.true_positives,
            "false_positives": self.false_positives,
            "false_negatives": self.false_negatives,
            "duplicate_predictions": self.duplicate_predictions,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
            "tolerance_frames": self.tolerance_frames,
            "pair_identity_checked": self.pair_identity_checked,
        }


def _identity_compatible(pred: PredictedConflict, label: LabelledConflict,
                         require_pair_identity: bool) -> bool:
    """Pair identity test, skipped per-field when the label omits a field."""
    if not require_pair_identity:
        return True
    if label.vehicle_id is not None and pred.vehicle_id is not None \
            and int(label.vehicle_id) != int(pred.vehicle_id):
        return False
    if label.vru_id is not None and pred.vru_id is not None \
            and int(label.vru_id) != int(pred.vru_id):
        return False
    if label.vru_category and pred.vru_category \
            and label.vru_category != pred.vru_category:
        return False
    return True


def match_conflict_events(
    predictions: Sequence[PredictedConflict],
    labels: Sequence[LabelledConflict],
    tolerance_frames: int = DEFAULT_TOLERANCE_FRAMES,
    require_pair_identity: bool = True,
    count_duplicates_as_false_positives: bool = False,
) -> EventMatching:
    """Match flagged events against human-labelled conflict episodes.

    See the module docstring for the full rule. Degenerate input is
    handled rather than rejected: empty predictions give recall 0 with
    precision None, empty labels give precision 0 with recall None, and
    both empty give an all-zero result with both None.
    """
    tolerance_frames = max(0, int(tolerance_frames))
    preds = list(predictions)
    labs = list(labels)

    # Whether identity was *actually* used: asking for it but having no
    # label carry an ID means the metrics are time-only, and the result
    # must say so rather than imply a stricter test than was applied.
    identity_available = any(
        l.vehicle_id is not None or l.vru_id is not None or bool(l.vru_category)
        for l in labs
    )
    result = EventMatching(
        tolerance_frames=tolerance_frames,
        pair_identity_checked=bool(require_pair_identity and identity_available),
        n_predictions=len(preds),
        n_labels=len(labs),
    )

    # Candidate (temporal distance, pred index, label index), sorted so the
    # tightest temporal fit is assigned first. Ties break on index, which
    # keeps the result deterministic.
    candidates: List[Tuple[int, int, int]] = []
    for pi, pred in enumerate(preds):
        for li, label in enumerate(labs):
            if not label.contains(pred.frame, tolerance_frames):
                continue
            if not _identity_compatible(pred, label, require_pair_identity):
                continue
            candidates.append((label.distance_to(pred.frame), pi, li))
    candidates.sort()

    pred_taken: Dict[int, int] = {}
    label_taken: Dict[int, int] = {}
    duplicate_preds: List[int] = []

    for _dist, pi, li in candidates:
        if pi in pred_taken:
            continue
        if li in label_taken:
            # This prediction could only have matched an already-satisfied
            # label: it is a repeat firing of the same encounter.
            duplicate_preds.append(pi)
            pred_taken[pi] = li
            continue
        pred_taken[pi] = li
        label_taken[li] = pi
        result.matches.append((pi, li))

    result.matches.sort()
    result.true_positives = len(result.matches)
    result.duplicate_predictions = len(duplicate_preds)
    result.unmatched_label_indices = [li for li in range(len(labs)) if li not in label_taken]
    result.false_negatives = len(result.unmatched_label_indices)

    matched_preds = {pi for pi, _ in result.matches}
    duplicates = set(duplicate_preds)
    result.unmatched_prediction_indices = [
        pi for pi in range(len(preds)) if pi not in matched_preds and pi not in duplicates
    ]
    result.false_positives = len(result.unmatched_prediction_indices)
    if count_duplicates_as_false_positives:
        result.false_positives += result.duplicate_predictions

    return result


# ── detection-level comparison ──────────────────────────────────────────
def iou_matrix(a: Sequence[BoxDetection], b: Sequence[BoxDetection]) -> np.ndarray:
    """Pairwise IoU. Returns shape (len(a), len(b)); empty input gives an
    empty array of the right shape rather than raising."""
    if not a or not b:
        return np.zeros((len(a), len(b)), dtype=float)
    A = np.asarray([d.xyxy for d in a], dtype=float)
    B = np.asarray([d.xyxy for d in b], dtype=float)
    ix1 = np.maximum(A[:, None, 0], B[None, :, 0])
    iy1 = np.maximum(A[:, None, 1], B[None, :, 1])
    ix2 = np.minimum(A[:, None, 2], B[None, :, 2])
    iy2 = np.minimum(A[:, None, 3], B[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = np.clip(A[:, 2] - A[:, 0], 0, None) * np.clip(A[:, 3] - A[:, 1], 0, None)
    area_b = np.clip(B[:, 2] - B[:, 0], 0, None) * np.clip(B[:, 3] - B[:, 1], 0, None)
    union = area_a[:, None] + area_b[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(union > 0, inter / union, 0.0)
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)


@dataclass
class CategoryAgreement:
    """Per-category outcome of matching one detection set against another.

    `recall` and `precision` are named from the point of view of the set
    under test: recall = share of *reference* boxes it reproduced,
    precision = share of *its own* boxes the reference also has. When the
    reference is another model rather than ground truth these are
    agreement rates — the asymmetry between them is the informative part,
    not either number alone.
    """
    category: str
    reference_boxes: int = 0
    predicted_boxes: int = 0
    matched: int = 0

    @property
    def recall(self) -> Optional[float]:
        return self.matched / self.reference_boxes if self.reference_boxes else None

    @property
    def precision(self) -> Optional[float]:
        return self.matched / self.predicted_boxes if self.predicted_boxes else None

    @property
    def f1(self) -> Optional[float]:
        p, r = self.precision, self.recall
        if p is None or r is None or (p + r) == 0:
            return None
        return 2 * p * r / (p + r)

    @property
    def missed(self) -> int:
        return self.reference_boxes - self.matched

    @property
    def extra(self) -> int:
        return self.predicted_boxes - self.matched

    def to_dict(self) -> Dict[str, object]:
        return {
            "category": self.category,
            "reference_boxes": self.reference_boxes,
            "predicted_boxes": self.predicted_boxes,
            "matched": self.matched,
            "missed_vs_reference": self.missed,
            "extra_vs_reference": self.extra,
            "recall": self.recall,
            "precision": self.precision,
            "f1": self.f1,
        }


@dataclass
class DetectionComparison:
    """Detection-level comparison, overall and split by category.

    `frames_compared` counts frames in which at least one of the two sets
    has a box. Frames where both sets are empty contribute nothing to any
    count, so they are not included — the field is a description of the
    comparison's support, not of the clip's length.
    """
    iou_threshold: float = DEFAULT_IOU_THRESHOLD
    frames_compared: int = 0
    overall: CategoryAgreement = field(
        default_factory=lambda: CategoryAgreement("all"))
    per_category: Dict[str, CategoryAgreement] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "iou_threshold": self.iou_threshold,
            "frames_compared": self.frames_compared,
            "overall": self.overall.to_dict(),
            "per_category": {k: v.to_dict() for k, v in sorted(self.per_category.items())},
        }


def _greedy_match(ious: np.ndarray, iou_threshold: float) -> int:
    """Count one-to-one matches, taking the highest IoU first.

    Greedy rather than Hungarian: with a handful of boxes per frame the
    assignments are effectively non-overlapping, and greedy-by-IoU is what
    standard detection evaluation protocols use, so the number stays
    comparable with published figures.
    """
    if ious.size == 0:
        return 0
    order = np.dstack(np.unravel_index(np.argsort(ious, axis=None)[::-1], ious.shape))[0]
    used_a: set = set()
    used_b: set = set()
    matched = 0
    for i, j in order:
        v = ious[i, j]
        if v < iou_threshold:
            break
        i, j = int(i), int(j)
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        matched += 1
    return matched


def compare_detections(
    predicted: Iterable[BoxDetection],
    reference: Iterable[BoxDetection],
    iou_threshold: float = DEFAULT_IOU_THRESHOLD,
    match_within_category: bool = True,
) -> DetectionComparison:
    """Match two sets of per-frame detections by IoU.

    Boxes are matched inside the same frame, and (by default) inside the
    same category — a vehicle box that happens to overlap a pedestrian box
    is not a successful detection of that pedestrian. Set
    `match_within_category=False` to measure localisation agreement while
    ignoring class confusion.

    Works on empty input: a comparison of nothing against nothing returns
    zeroed counts with `None` rates rather than raising or inventing 1.0.
    """
    pred_list = list(predicted)
    ref_list = list(reference)
    result = DetectionComparison(iou_threshold=float(iou_threshold))

    by_frame: Dict[int, Tuple[List[BoxDetection], List[BoxDetection]]] = {}
    for d in pred_list:
        by_frame.setdefault(int(d.frame), ([], []))[0].append(d)
    for d in ref_list:
        by_frame.setdefault(int(d.frame), ([], []))[1].append(d)
    result.frames_compared = len(by_frame)

    categories = {d.category for d in pred_list} | {d.category for d in ref_list}
    for c in categories:
        result.per_category[c] = CategoryAgreement(c)

    for _frame, (preds, refs) in by_frame.items():
        if match_within_category:
            groups = sorted({d.category for d in preds} | {d.category for d in refs})
            for c in groups:
                p = [d for d in preds if d.category == c]
                r = [d for d in refs if d.category == c]
                m = _greedy_match(iou_matrix(p, r), iou_threshold)
                agg = result.per_category[c]
                agg.predicted_boxes += len(p)
                agg.reference_boxes += len(r)
                agg.matched += m
                result.overall.predicted_boxes += len(p)
                result.overall.reference_boxes += len(r)
                result.overall.matched += m
        else:
            m = _greedy_match(iou_matrix(preds, refs), iou_threshold)
            result.overall.predicted_boxes += len(preds)
            result.overall.reference_boxes += len(refs)
            result.overall.matched += m
            for c in {d.category for d in preds} | {d.category for d in refs}:
                agg = result.per_category[c]
                agg.predicted_boxes += sum(1 for d in preds if d.category == c)
                agg.reference_boxes += sum(1 for d in refs if d.category == c)

    return result


# ── I/O ─────────────────────────────────────────────────────────────────
def _maybe_int(value) -> Optional[int]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _maybe_float(value) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return None if math.isnan(f) else f


def load_labels(path: str) -> Tuple[List[LabelledConflict], Dict[str, object]]:
    """Read a labels JSON written by `tools/label_conflicts.py`.

    Returns (labels, metadata). Metadata carries the clip name, fps and
    labelling provenance, which the report needs so a precision figure is
    always attributable to who produced the labels and over what footage.
    """
    with open(path, "r") as f:
        payload = json.load(f)
    raw = payload.get("conflicts", payload if isinstance(payload, list) else [])
    labels = [
        LabelledConflict(
            start_frame=int(item["start_frame"]),
            end_frame=int(item["end_frame"]),
            vehicle_id=_maybe_int(item.get("vehicle_id")),
            vru_id=_maybe_int(item.get("vru_id")),
            vru_category=(item.get("vru_category") or None),
            severity=(item.get("severity") or None),
            notes=item.get("notes", ""),
        )
        for item in raw
    ]
    meta = {k: v for k, v in payload.items() if k != "conflicts"} \
        if isinstance(payload, dict) else {}
    return labels, meta


def load_predicted_events(path: str) -> List[PredictedConflict]:
    """Read a pipeline `*_nearmiss.csv` into PredictedConflict rows."""
    out: List[PredictedConflict] = []
    with open(path, "r", newline="") as f:
        for row in csv.DictReader(f):
            frame = _maybe_int(row.get("frame"))
            if frame is None:
                continue
            out.append(PredictedConflict(
                frame=frame,
                vehicle_id=_maybe_int(row.get("vehicle_id")),
                vru_id=_maybe_int(row.get("vru_id")),
                vru_category=(row.get("vru_category") or None),
                ttc_seconds=_maybe_float(row.get("ttc_seconds")),
                distance_px=_maybe_float(row.get("distance_px")),
                distance_m=_maybe_float(row.get("distance_m")),
            ))
    return out


def load_detections_jsonl(path: str) -> List[BoxDetection]:
    """Read per-frame detections from a JSONL dump.

    One JSON object per line: {"frame": int, "boxes":
    [[x1,y1,x2,y2,conf,"category"], ...]}. This is the format
    `tools/measure_detection_gap.py` writes, kept dumb on purpose so a
    dump stays readable and diffable years later.
    """
    out: List[BoxDetection] = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            frame = int(rec["frame"])
            for b in rec.get("boxes", []):
                out.append(BoxDetection(
                    frame=frame,
                    xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                    confidence=float(b[4]),
                    category=str(b[5]),
                ))
    return out


def evaluate_run(near_miss_csv: str, labels_json: str,
                 tolerance_frames: int = DEFAULT_TOLERANCE_FRAMES,
                 require_pair_identity: bool = True) -> Dict[str, object]:
    """Convenience front door: a pipeline event log plus a labels file in,
    a JSON-serialisable metrics block out. Carries the label provenance
    through so no metric is ever reported without its source."""
    labels, meta = load_labels(labels_json)
    preds = load_predicted_events(near_miss_csv)
    matching = match_conflict_events(
        preds, labels,
        tolerance_frames=tolerance_frames,
        require_pair_identity=require_pair_identity,
    )
    return {
        "near_miss_csv": near_miss_csv,
        "labels_json": labels_json,
        "label_metadata": meta,
        "metrics": matching.to_dict(),
    }
