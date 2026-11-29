"""Exposure normalisation, the Conflict Rate Index, and finding generation.

`load_run` reads two CSVs, so these tests write small CSVs into tmp_path
rather than touching anything in outputs/.
"""

import csv

import pytest

from src.analysis import (CATEGORIES, PLAUSIBLE_MAX_PER_MIN, ClipReport,
                          Finding, diagnose, format_report, load_run,
                          rank_sites)

FPS = 25.0

# The real column names src/pipeline.py writes, so a rename on either side
# shows up here rather than silently producing empty statistics.
DENSITY_FIELDS = ("frame", "timestamp", "vehicle", "pedestrian", "cyclist")
EVENT_FIELDS = ("frame", "timestamp", "video_time_s", "vehicle_id", "vru_id",
                "vru_category", "distance_px", "ttc_seconds",
                "closing_px_per_frame", "distance_m", "closing_mps",
                "vehicle_speed_mps", "veh_x", "veh_y", "vru_x", "vru_y")


def write_csv(path, fields, rows):
    with open(path, "w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(fields))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return str(path)


def density_rows(n, vehicle=2, pedestrian=1, cyclist=0):
    return [{"frame": i, "timestamp": round(i / FPS, 2), "vehicle": vehicle,
             "pedestrian": pedestrian, "cyclist": cyclist}
            for i in range(n)]


def event_rows(n, ttc=1.0, vru_category="pedestrian", distance_m="",
               distinct_pairs=None):
    pairs = distinct_pairs if distinct_pairs is not None else n
    return [{"frame": i, "timestamp": round(i / FPS, 2),
             "video_time_s": round(i / FPS, 2),
             "vehicle_id": 1 + (i % pairs), "vru_id": 100 + (i % pairs),
             "vru_category": vru_category, "distance_px": 50.0,
             "ttc_seconds": ttc, "closing_px_per_frame": 4.0,
             "distance_m": distance_m, "closing_mps": "",
             "vehicle_speed_mps": "", "veh_x": 10.0, "veh_y": 20.0,
             "vru_x": 60.0, "vru_y": 20.0}
            for i in range(n)]


def run(tmp_path, density, events, name="site", fps=FPS):
    return load_run(
        name,
        write_csv(tmp_path / "nearmiss.csv", EVENT_FIELDS, events),
        write_csv(tmp_path / "density.csv", DENSITY_FIELDS, density),
        fps=fps,
    )


# ── exposure and the Conflict Rate Index ────────────────────────────────
def test_exposure_is_vehicle_vru_co_presence_integrated_over_time(tmp_path):
    # One vehicle sharing the scene with one VRU for one second is one
    # pair-second: 50 frames of 2 vehicles and (1 ped + 1 cyc) is
    # 50 * 2 * 2 / 25 fps = 8 pair-seconds.
    report = run(tmp_path, density_rows(50, vehicle=2, pedestrian=1, cyclist=1),
                 event_rows(0))
    assert report.exposure_pair_seconds == pytest.approx(8.0)


def test_vehicles_alone_or_vrus_alone_generate_no_exposure(tmp_path):
    vehicles_only = run(tmp_path, density_rows(50, vehicle=5, pedestrian=0,
                                               cyclist=0), event_rows(0))
    assert vehicles_only.exposure_pair_seconds == pytest.approx(0.0)

    peds_only = run(tmp_path, density_rows(50, vehicle=0, pedestrian=5,
                                           cyclist=0), event_rows(0))
    assert peds_only.exposure_pair_seconds == pytest.approx(0.0)


def test_conflict_rate_index_is_conflicts_per_1000_pair_seconds(tmp_path):
    report = run(tmp_path, density_rows(50, vehicle=2, pedestrian=1, cyclist=1),
                 event_rows(4))
    assert report.exposure_pair_seconds == pytest.approx(8.0)
    assert report.conflict_rate_index == pytest.approx(4 / 8.0 * 1000)


def test_a_busier_site_with_the_same_count_scores_a_lower_index(tmp_path):
    # The property the index exists for: raw counts rank busy junctions
    # above dangerous ones, so twice the traffic must halve the index.
    quiet = run(tmp_path, density_rows(50, vehicle=1, pedestrian=1),
                event_rows(10))
    quiet_cri = quiet.conflict_rate_index
    busy = run(tmp_path, density_rows(50, vehicle=2, pedestrian=1),
               event_rows(10))
    assert busy.conflict_rate_index == pytest.approx(quiet_cri / 2)


def test_zero_exposure_yields_no_index_rather_than_a_division_error(tmp_path):
    report = run(tmp_path, density_rows(50, vehicle=0, pedestrian=0, cyclist=0),
                 event_rows(3))
    assert report.exposure_pair_seconds == 0.0
    assert report.conflict_rate_index is None


def test_mean_counts_and_duration_come_from_the_density_log(tmp_path):
    rows = density_rows(25, vehicle=4, pedestrian=2, cyclist=1)
    report = run(tmp_path, rows, event_rows(0))

    assert report.frames == 25
    assert report.duration_s == pytest.approx(1.0)
    assert set(report.mean_counts) == set(CATEGORIES)
    assert report.mean_counts["vehicle"] == pytest.approx(4.0)
    assert report.mean_counts["cyclist"] == pytest.approx(1.0)


def test_events_per_minute_is_derived_from_the_clip_duration(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(6))   # 60 s at 25 fps
    assert report.duration_s == pytest.approx(60.0)
    assert report.events_per_min == pytest.approx(6.0)


# ── empty and degenerate inputs ─────────────────────────────────────────
def test_an_empty_density_log_does_not_divide_by_zero(tmp_path):
    report = run(tmp_path, [], [])

    assert report.frames == 0
    assert report.duration_s == 0.0
    assert report.events_per_min == 0.0
    assert report.exposure_pair_seconds == 0.0
    assert report.conflict_rate_index is None
    assert all(v == 0.0 for v in report.mean_counts.values())


def test_an_empty_event_log_leaves_the_ttc_statistics_undefined(tmp_path):
    report = run(tmp_path, density_rows(50), [])

    assert report.events == 0
    assert report.distinct_pairs == 0
    assert report.ttc_median is None
    assert report.ttc_p10 is None
    assert report.severe_events == 0
    assert report.repeat_ratio == 0.0


def test_fps_of_zero_does_not_divide_by_zero(tmp_path):
    report = run(tmp_path, density_rows(50), event_rows(3), fps=0)
    assert report.duration_s == 0.0
    assert report.exposure_pair_seconds == 0.0
    assert report.events_per_min == 0.0


def test_blank_and_unparseable_numeric_cells_are_treated_as_absent(tmp_path):
    events = event_rows(3)
    events[0]["ttc_seconds"] = ""
    events[1]["ttc_seconds"] = "n/a"
    report = run(tmp_path, density_rows(50), events)

    assert report.events == 3            # the rows still count as events
    assert report.ttc_median == pytest.approx(1.0)   # only the parseable TTC


# ── distinct pairs and repeats ──────────────────────────────────────────
def test_distinct_pairs_and_repeat_ratio_count_encounters_not_rows(tmp_path):
    report = run(tmp_path, density_rows(50), event_rows(9, distinct_pairs=3))

    assert report.events == 9
    assert report.distinct_pairs == 3
    assert report.repeat_ratio == pytest.approx(3.0)


def test_metric_events_counts_only_rows_carrying_a_ground_distance(tmp_path):
    events = event_rows(4)
    events[0]["distance_m"] = 2.4
    events[1]["distance_m"] = 1.1
    report = run(tmp_path, density_rows(50), events)

    assert report.metric_events == 2


def test_severe_events_are_those_under_half_a_second(tmp_path):
    events = event_rows(2, ttc=0.2) + event_rows(3, ttc=1.2)
    report = run(tmp_path, density_rows(50), events)

    assert report.severe_events == 2
    assert report.ttc_median == pytest.approx(1.2)


# ── findings ────────────────────────────────────────────────────────────
def codes(report) -> set:
    return {f.code for f in report.findings}


def test_sustained_co_presence_with_no_events_is_reported_as_scale_blindness(tmp_path):
    # Zero conflicts amid heavy traffic means the pixel threshold is too
    # tight for the camera's scale, not that the junction is safe.
    report = run(tmp_path, density_rows(500, vehicle=3, pedestrian=2),
                 event_rows(0))

    assert report.exposure_pair_seconds > 5
    assert "SCALE-BLIND" in codes(report)
    assert next(f for f in report.findings
                if f.code == "SCALE-BLIND").severity == "critical"


def test_no_events_and_no_exposure_is_not_called_scale_blind(tmp_path):
    report = run(tmp_path, density_rows(10, vehicle=0, pedestrian=0),
                 event_rows(0))
    assert "SCALE-BLIND" not in codes(report)


@pytest.mark.parametrize("events_per_min,expected", [
    (1.0, None),                        # inside the plausible band
    (4.0, "RATE-HIGH"),                 # above it
    (40.0, "RATE-IMPLAUSIBLE"),         # far above it
])
def test_event_rate_is_graded_against_what_real_junctions_produce(
        tmp_path, events_per_min, expected):
    frames = 1500                                       # 60 s at 25 fps
    n_events = int(events_per_min)
    report = run(tmp_path, density_rows(frames),
                 event_rows(n_events, distinct_pairs=max(n_events, 1)))

    assert report.events_per_min == pytest.approx(events_per_min)
    rate_codes = codes(report) & {"RATE-HIGH", "RATE-IMPLAUSIBLE"}
    assert rate_codes == ({expected} if expected else set())


def test_the_plausible_rate_band_is_the_documented_one():
    assert PLAUSIBLE_MAX_PER_MIN == pytest.approx(2.0)


def test_repeated_logging_of_one_encounter_is_reported_as_a_short_cooldown(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(9, distinct_pairs=2))

    assert report.repeat_ratio > 2.0
    assert "COOLDOWN-SHORT" in codes(report)
    finding = next(f for f in report.findings if f.code == "COOLDOWN-SHORT")
    assert "cooldown_frames" in finding.recommendation


def test_pixel_only_events_are_reported_as_not_comparable_between_sites(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(1))
    assert report.metric_events == 0
    assert "UNCALIBRATED" in codes(report)


def test_calibrated_events_are_not_reported_as_uncalibrated(tmp_path):
    events = event_rows(1)
    events[0]["distance_m"] = 2.0
    report = run(tmp_path, density_rows(1500), events)
    assert "UNCALIBRATED" not in codes(report)


def test_cyclist_over_representation_is_flagged_as_a_geometry_problem(tmp_path):
    events = event_rows(4, vru_category="cyclist") + event_rows(4)
    report = run(tmp_path, density_rows(1500), events)
    assert "CYCLIST-EXPOSED" in codes(report)


def test_a_small_cyclist_share_is_not_flagged(tmp_path):
    events = event_rows(1, vru_category="cyclist") + event_rows(9)
    report = run(tmp_path, density_rows(1500), events)
    assert "CYCLIST-EXPOSED" not in codes(report)


def test_a_distribution_jammed_against_the_threshold_is_flagged_as_shallow(tmp_path):
    # All events just inside the TTC threshold and none genuinely severe:
    # the threshold is choosing the events rather than the physics.
    report = run(tmp_path, density_rows(1500), event_rows(10, ttc=1.4,
                                                          distinct_pairs=10))
    assert "TTC-SHALLOW" in codes(report)


def test_findings_are_ordered_critical_then_major_then_advisory(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(40, distinct_pairs=2))

    ranks = [f.rank for f in report.findings]
    assert ranks == sorted(ranks)
    assert report.findings[0].severity == "critical"


def test_every_finding_carries_evidence_and_a_recommendation(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(40, distinct_pairs=2))

    assert report.findings
    for finding in report.findings:
        assert finding.evidence
        assert finding.recommendation.strip()
        assert finding.headline.strip()


def test_an_unknown_severity_sorts_last():
    assert Finding(code="X", severity="unknown", headline="h").rank == 3


def test_diagnose_on_a_clean_report_returns_nothing_to_complain_about():
    clean = ClipReport(
        name="clean", frames=1500, duration_s=60.0,
        mean_counts={"vehicle": 2.0, "pedestrian": 1.0, "cyclist": 0.1},
        events=1, events_per_min=1.0, distinct_pairs=1, ttc_median=0.3,
        ttc_p10=0.3, severe_events=1, exposure_pair_seconds=100.0,
        conflict_rate_index=10.0, metric_events=1,
    )
    assert diagnose(clean, [{"vru_category": "pedestrian"}]) == []


# ── cross-site ranking ──────────────────────────────────────────────────
def make_report(name, cri):
    return ClipReport(
        name=name, frames=100, duration_s=4.0,
        mean_counts={c: 1.0 for c in CATEGORIES}, events=1, events_per_min=1.0,
        distinct_pairs=1, ttc_median=1.0, ttc_p10=1.0, severe_events=0,
        exposure_pair_seconds=10.0 if cri is not None else 0.0,
        conflict_rate_index=cri, metric_events=1,
    )


def test_sites_rank_by_conflict_rate_index_with_unmeasurable_sites_last():
    # A site with no measurable exposure is reported as unmeasured, never
    # as safe, so it must not win the "safest" slot by default.
    ranked = rank_sites([make_report("mid", 20.0), make_report("unmeasured", None),
                         make_report("worst", 90.0), make_report("best", 1.0)])
    assert [r.name for r in ranked] == ["worst", "mid", "best", "unmeasured"]


def test_ranking_an_empty_list_is_empty():
    assert rank_sites([]) == []


def test_format_report_mentions_the_headline_numbers_and_findings(tmp_path):
    report = run(tmp_path, density_rows(1500), event_rows(40, distinct_pairs=2))
    text = format_report(report)

    assert "site" in text
    assert "events" in text
    assert "exposure" in text
    for finding in report.findings:
        assert finding.code in text
