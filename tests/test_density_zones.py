"""Zones and per-frame density counting."""

import numpy as np
import pytest

from conftest import CYCLIST, PEDESTRIAN, VEHICLE, box_at, detections
from src.density import (DensityTracker, Zone, centroid_of, zones_from_config)


def rect(name: str, x0: int, y0: int, x1: int, y1: int) -> Zone:
    return Zone(name=name,
                polygon=np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                                 dtype=np.int32))


SQUARE = rect("square", 100, 100, 300, 300)


# ── point-in-polygon membership ─────────────────────────────────────────
@pytest.mark.parametrize("point,inside", [
    ((200.0, 200.0), True),      # interior
    ((50.0, 200.0), False),      # left of the polygon
    ((400.0, 200.0), False),     # right of it
    ((200.0, 50.0), False),      # above it
    ((200.0, 400.0), False),     # below it
])
def test_zone_membership_for_interior_and_exterior_points(point, inside):
    assert SQUARE.contains(point) is inside


@pytest.mark.parametrize("point", [
    (100.0, 200.0),     # on the left edge
    (200.0, 300.0),     # on the bottom edge
    (100.0, 100.0),     # exactly on a vertex
])
def test_a_point_exactly_on_a_zone_edge_counts_as_inside(point):
    # cv2.pointPolygonTest returns 0 on the boundary and the code treats
    # >= 0 as inside, so the boundary is inclusive. Pinned because the
    # alternative silently drops tracks that straddle a zone edge.
    assert SQUARE.contains(point) is True


def test_zone_membership_is_unaffected_by_sub_pixel_coordinates():
    assert SQUARE.contains((100.5, 100.5)) is True
    assert SQUARE.contains((99.5, 200.0)) is False


def test_centroid_is_the_box_centre():
    assert centroid_of((10.0, 20.0, 30.0, 60.0)) == (20.0, 40.0)


# ── building zones from config ──────────────────────────────────────────
def test_zones_from_config_builds_named_int32_polygons():
    zones = zones_from_config([
        {"name": "crosswalk", "points": [[0, 0], [10, 0], [10, 10], [0, 10]]},
        {"name": "road", "points": [[20, 20], [40, 20], [30, 40]]},
    ])
    assert [z.name for z in zones] == ["crosswalk", "road"]
    assert zones[0].polygon.dtype == np.int32
    assert zones[1].polygon.shape == (3, 2)


@pytest.mark.parametrize("block", [None, []])
def test_a_missing_or_empty_zone_block_means_global_counts_only(block):
    assert zones_from_config(block) == []


@pytest.mark.parametrize("points", [
    [[0, 0], [10, 0]],                      # fewer than 3 points
    [[0, 0]],
    [[0, 0, 0], [1, 1, 1], [2, 2, 2]],      # not [x, y] pairs
])
def test_a_malformed_polygon_raises_rather_than_silently_degrading(points):
    with pytest.raises(ValueError):
        zones_from_config([{"name": "bad", "points": points}])


def test_the_malformed_polygon_error_names_the_offending_zone():
    with pytest.raises(ValueError, match="kerb"):
        zones_from_config([{"name": "kerb", "points": [[0, 0], [1, 1]]}])


# ── counting ────────────────────────────────────────────────────────────
def test_global_counts_are_per_category():
    tracker = DensityTracker(zones=[])
    snap = tracker.update(detections([
        (1, VEHICLE, box_at(10.0, 10.0)),
        (2, VEHICLE, box_at(20.0, 10.0)),
        (3, PEDESTRIAN, box_at(30.0, 10.0)),
        (4, CYCLIST, box_at(40.0, 10.0)),
    ]))
    assert snap.counts == {"vehicle": 2, "pedestrian": 1, "cyclist": 1}


def test_unrecognised_class_ids_are_not_counted():
    tracker = DensityTracker(zones=[])
    snap = tracker.update(detections([
        (1, VEHICLE, box_at(10.0, 10.0)),
        (2, 42, box_at(20.0, 10.0)),
    ]))
    assert snap.counts == {"vehicle": 1, "pedestrian": 0, "cyclist": 0}


def test_an_empty_frame_yields_zero_counts_for_every_category_and_zone():
    tracker = DensityTracker(zones=[SQUARE])
    snap = tracker.update(detections([]))

    assert snap.counts == {"vehicle": 0, "pedestrian": 0, "cyclist": 0}
    assert snap.zone_counts == {
        "square": {"vehicle": 0, "pedestrian": 0, "cyclist": 0}}


def test_every_configured_zone_appears_even_when_it_is_empty():
    tracker = DensityTracker(zones=[SQUARE, rect("far", 900, 900, 1000, 1000)])
    snap = tracker.update(detections([(1, VEHICLE, box_at(200.0, 200.0))]))

    assert set(snap.zone_counts) == {"square", "far"}
    assert snap.zone_counts["far"]["vehicle"] == 0
    assert snap.zone_counts["square"]["vehicle"] == 1
    assert tracker.zone_names == ["square", "far"]


def test_overlapping_zones_each_count_the_same_track():
    # Documented behaviour: zones may overlap and a track counts toward
    # every zone it falls in, so zone totals are not a partition of the
    # frame total and must not be summed.
    tracker = DensityTracker(zones=[rect("a", 0, 0, 200, 200),
                                    rect("b", 100, 100, 300, 300)])
    snap = tracker.update(detections([(1, PEDESTRIAN, box_at(150.0, 150.0))]))

    assert snap.counts["pedestrian"] == 1
    assert snap.zone_counts["a"]["pedestrian"] == 1
    assert snap.zone_counts["b"]["pedestrian"] == 1


def test_a_track_outside_every_zone_still_counts_globally():
    tracker = DensityTracker(zones=[SQUARE])
    snap = tracker.update(detections([(1, VEHICLE, box_at(900.0, 900.0))]))

    assert snap.counts["vehicle"] == 1
    assert snap.zone_counts["square"]["vehicle"] == 0


def test_zone_membership_uses_the_box_centroid():
    # A box whose centroid is outside the zone does not count, even when
    # part of the box overlaps it.
    tracker = DensityTracker(zones=[SQUARE])
    snap = tracker.update(detections([(1, VEHICLE, box_at(320.0, 200.0, w=80.0))]))
    assert snap.zone_counts["square"]["vehicle"] == 0

    snap = tracker.update(detections([(1, VEHICLE, box_at(280.0, 200.0, w=80.0))]))
    assert snap.zone_counts["square"]["vehicle"] == 1


# ── rolling average ─────────────────────────────────────────────────────
def test_rolling_average_of_an_empty_history_is_zero_not_a_division_error():
    assert DensityTracker().rolling_average() == {
        "vehicle": 0.0, "pedestrian": 0.0, "cyclist": 0.0}


def test_snapshot_timestamps_are_wall_clock_not_video_time():
    # Worth knowing rather than relying on: a snapshot is stamped with
    # time.time(), and _trim_old compares that against window_seconds. So
    # `window_seconds` is a window over *processing* time, not over the
    # clip. Offline, where a 60 s clip can be processed in 10 s, the
    # "60-second rolling average" covers the whole clip. The pipeline does
    # not call rolling_average(), so no published figure depends on it.
    import time
    before = time.time()
    snap = DensityTracker().update(detections([]))
    assert before <= snap.timestamp <= time.time()


def test_rolling_average_is_the_mean_over_the_frames_seen():
    tracker = DensityTracker(window_seconds=600)
    tracker.update(detections([(1, VEHICLE, box_at(10.0, 10.0)),
                               (2, VEHICLE, box_at(20.0, 10.0))]))
    tracker.update(detections([(1, VEHICLE, box_at(10.0, 10.0))]))
    tracker.update(detections([]))

    avg = tracker.rolling_average()
    assert avg["vehicle"] == pytest.approx(1.0)
    assert avg["pedestrian"] == pytest.approx(0.0)
