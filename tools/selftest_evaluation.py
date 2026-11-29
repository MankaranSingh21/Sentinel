"""
selftest_evaluation.py
Assertion-based self-test for src/evaluation.py, kept outside tests/
because another agent owns that directory.

Run:
    PYTHONPATH=. python3 -W ignore tools/selftest_evaluation.py

It checks the matching rule behaves as documented (early firing is a true
positive, identity mismatches are not credited, duplicates are counted
separately) and that every entry point survives empty and degenerate
input instead of raising.
"""

from __future__ import annotations

from src.evaluation import (
    BoxDetection,
    LabelledConflict,
    PredictedConflict,
    compare_detections,
    iou_matrix,
    match_conflict_events,
)


def check(name: str, condition: bool) -> None:
    print(f"{'PASS' if condition else 'FAIL'}  {name}")
    assert condition, name


def main() -> None:
    # ── event matching ──────────────────────────────────────────────────
    labels = [
        LabelledConflict(100, 140, vehicle_id=7, vru_id=12, vru_category="pedestrian"),
        LabelledConflict(300, 320, vehicle_id=3, vru_id=30, vru_category="cyclist"),
    ]

    # fires 4 frames before the operator's start mark -> still a TP
    m = match_conflict_events(
        [PredictedConflict(96, 7, 12, "pedestrian")], labels[:1], tolerance_frames=15)
    check("early firing inside tolerance is a TP", m.true_positives == 1 and m.false_positives == 0)

    # outside tolerance -> FP + FN
    m = match_conflict_events(
        [PredictedConflict(60, 7, 12, "pedestrian")], labels[:1], tolerance_frames=15)
    check("firing outside tolerance is FP+FN",
          m.true_positives == 0 and m.false_positives == 1 and m.false_negatives == 1)

    # right time, wrong pair -> not credited
    m = match_conflict_events(
        [PredictedConflict(120, 99, 98, "pedestrian")], labels[:1], tolerance_frames=15)
    check("identity mismatch is not credited", m.true_positives == 0 and m.false_positives == 1)

    # identity ignored on request
    m = match_conflict_events(
        [PredictedConflict(120, 99, 98, "pedestrian")], labels[:1],
        tolerance_frames=15, require_pair_identity=False)
    check("identity can be waived", m.true_positives == 1)

    # repeat firings of the same encounter
    preds = [PredictedConflict(105, 7, 12, "pedestrian"),
             PredictedConflict(135, 7, 12, "pedestrian")]
    m = match_conflict_events(preds, labels[:1])
    check("duplicates counted separately, not as FP",
          m.true_positives == 1 and m.duplicate_predictions == 1 and m.false_positives == 0)
    m = match_conflict_events(preds, labels[:1], count_duplicates_as_false_positives=True)
    check("duplicates can be charged as FP", m.false_positives == 1)

    # two labels in flight, one matched each -> no cross-crediting
    m = match_conflict_events(
        [PredictedConflict(110, 7, 12, "pedestrian"),
         PredictedConflict(310, 3, 30, "cyclist")], labels)
    check("two encounters match one-to-one",
          m.true_positives == 2 and m.false_positives == 0 and m.false_negatives == 0)
    check("perfect run gives p=r=f1=1",
          m.precision == 1.0 and m.recall == 1.0 and m.f1 == 1.0)

    # labels without IDs: time-only matching, and the result says so
    m = match_conflict_events(
        [PredictedConflict(110, 7, 12, "pedestrian")], [LabelledConflict(100, 140)])
    check("label without IDs still matches on time", m.true_positives == 1)
    check("result records that identity was not checked", m.pair_identity_checked is False)

    # reversed operator range is normalised
    rev = LabelledConflict(140, 100)
    check("reversed range normalised", rev.start_frame == 100 and rev.end_frame == 140)

    # degenerate: nothing in, nothing out, no crash, undefined rates stay None
    m = match_conflict_events([], [])
    check("empty/empty gives None rates", m.precision is None and m.recall is None and m.f1 is None)
    m = match_conflict_events([], labels)
    check("no predictions -> recall 0, precision None",
          m.recall == 0.0 and m.precision is None and m.false_negatives == 2)
    m = match_conflict_events([PredictedConflict(10, 1, 2)], [])
    check("no labels -> precision 0, recall None",
          m.precision == 0.0 and m.recall is None and m.false_positives == 1)

    # ── detection comparison ───────────────────────────────────────────
    ref = [BoxDetection(0, (0, 0, 10, 20), "pedestrian"),
           BoxDetection(0, (50, 50, 70, 90), "pedestrian"),
           BoxDetection(0, (100, 100, 160, 140), "vehicle")]
    pred = [BoxDetection(0, (1, 1, 11, 21), "pedestrian"),
            BoxDetection(0, (100, 100, 160, 140), "vehicle")]
    c = compare_detections(pred, ref)
    ped = c.per_category["pedestrian"]
    check("per-category recall counts the missed pedestrian",
          ped.reference_boxes == 2 and ped.matched == 1 and ped.recall == 0.5)
    check("per-category precision is 1.0 when every box is confirmed",
          ped.precision == 1.0)
    check("overall aggregates both categories",
          c.overall.reference_boxes == 3 and c.overall.matched == 2)

    # class confusion is not a detection
    c = compare_detections([BoxDetection(0, (0, 0, 10, 20), "cyclist")],
                           [BoxDetection(0, (0, 0, 10, 20), "pedestrian")])
    check("same box, wrong class, is not a match", c.overall.matched == 0)
    c = compare_detections([BoxDetection(0, (0, 0, 10, 20), "cyclist")],
                           [BoxDetection(0, (0, 0, 10, 20), "pedestrian")],
                           match_within_category=False)
    check("class confusion can be ignored on request", c.overall.matched == 1)

    # degenerate boxes and empty sets
    check("iou of empty sets has the right shape", iou_matrix([], []).shape == (0, 0))
    z = compare_detections([BoxDetection(0, (5, 5, 5, 5), "vehicle")],
                           [BoxDetection(0, (5, 5, 5, 5), "vehicle")])
    check("zero-area boxes do not divide by zero", z.overall.matched == 0)
    e = compare_detections([], [])
    check("empty comparison gives None rates, no crash",
          e.overall.recall is None and e.overall.precision is None and e.frames_compared == 0)

    print("\nall self-tests passed")


if __name__ == "__main__":
    main()
