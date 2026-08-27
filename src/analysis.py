"""
analysis.py
Turns a run's logs into findings a traffic engineer can act on.

The pipeline answers "what happened". This module answers the two
questions anyone actually asks next: *is this junction dangerous
compared to others*, and *what should we change*.

Two ideas do the work.

**Exposure normalisation.** Raw conflict counts rank busy junctions above
dangerous ones — a junction with twice the traffic will show more
conflicts even if it is twice as safe per interaction. So conflicts are
divided by *exposure*: the co-presence of vehicles and vulnerable road
users, integrated over time. The resulting Conflict Rate Index is
comparable between junctions, between cameras, and between times of day.

**Conflicts as a leading indicator.** Collisions are too rare to rank
junctions from — a site may wait years to accumulate a usable crash
record. Conflicts occur orders of magnitude more often and precede the
same failures, so a few hours of footage can rank a network that crash
statistics would take years to rank.

Every finding carries the evidence behind it, so a recommendation can be
argued with rather than taken on faith.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence
import csv
import math
import statistics

CATEGORIES = ("vehicle", "pedestrian", "cyclist")

# Serious-conflict rates observed at real urban junctions run to a
# handful per hour, not per minute. A rate far above this is measuring
# the threshold, not the traffic.
PLAUSIBLE_MAX_PER_MIN = 2.0


@dataclass
class Finding:
    code: str
    severity: str            # "critical" | "major" | "advisory"
    headline: str
    evidence: List[str] = field(default_factory=list)
    recommendation: str = ""

    @property
    def rank(self) -> int:
        return {"critical": 0, "major": 1, "advisory": 2}.get(self.severity, 3)


@dataclass
class ClipReport:
    name: str
    frames: int
    duration_s: float
    mean_counts: Dict[str, float]
    events: int
    events_per_min: float
    distinct_pairs: int
    ttc_median: Optional[float]
    ttc_p10: Optional[float]
    severe_events: int
    exposure_pair_seconds: float
    conflict_rate_index: Optional[float]
    metric_events: int
    findings: List[Finding] = field(default_factory=list)

    @property
    def repeat_ratio(self) -> float:
        """Events per distinct pair. Above ~2 the cooldown is too short."""
        return self.events/self.distinct_pairs if self.distinct_pairs else 0.0


def _f(row: dict, key: str) -> Optional[float]:
    v = (row.get(key) or "").strip()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        return None


def load_run(name: str, near_miss_csv: str, density_csv: str,
             fps: float = 25.0) -> ClipReport:
    events = list(csv.DictReader(open(near_miss_csv)))
    density = list(csv.DictReader(open(density_csv)))

    frames = len(density)
    duration = frames/fps if fps else 0.0
    mean_counts = {
        c: (sum(int(r[c]) for r in density)/frames if frames else 0.0)
        for c in CATEGORIES
    }

    # Exposure: vehicle-VRU co-presence integrated over time. One vehicle
    # sharing the scene with one VRU for one second is one pair-second.
    exposure = sum(
        int(r["vehicle"])*(int(r["pedestrian"]) + int(r["cyclist"]))
        for r in density
    )/fps if fps else 0.0

    ttcs = sorted(t for t in (_f(r, "ttc_seconds") for r in events) if t is not None)
    pairs = {(r["vehicle_id"], r["vru_id"]) for r in events}
    metric_events = sum(1 for r in events if _f(r, "distance_m") is not None)

    report = ClipReport(
        name=name,
        frames=frames,
        duration_s=duration,
        mean_counts=mean_counts,
        events=len(events),
        events_per_min=len(events)/duration*60 if duration else 0.0,
        distinct_pairs=len(pairs),
        ttc_median=statistics.median(ttcs) if ttcs else None,
        ttc_p10=ttcs[max(0, int(len(ttcs)*0.1)-1)] if ttcs else None,
        severe_events=sum(1 for t in ttcs if t < 0.5),
        exposure_pair_seconds=exposure,
        conflict_rate_index=(len(events)/exposure*1000) if exposure > 0 else None,
        metric_events=metric_events,
    )
    report.findings = diagnose(report, events)
    return report


# ── diagnosis ───────────────────────────────────────────────────────────
def diagnose(r: ClipReport, events: Sequence[dict]) -> List[Finding]:
    out: List[Finding] = []

    if r.events == 0 and r.exposure_pair_seconds > 5:
        out.append(Finding(
            code="SCALE-BLIND",
            severity="critical",
            headline="Nothing flagged despite sustained vehicle–pedestrian co-presence",
            evidence=[
                f"{r.exposure_pair_seconds:.0f} vehicle–VRU pair-seconds observed",
                f"mean {r.mean_counts['vehicle']:.1f} vehicles and "
                f"{r.mean_counts['pedestrian']:.1f} pedestrians in frame",
                "zero events at the configured pixel threshold",
            ],
            recommendation=(
                "The pixel threshold is too tight for this camera's scale, not the "
                "junction too safe. In a wide or elevated view every object is small, "
                "so a real 2 m gap may span fewer pixels than the threshold. Calibrate "
                "the ground plane and set the threshold in metres."),
        ))

    if r.events_per_min > PLAUSIBLE_MAX_PER_MIN*4:
        out.append(Finding(
            code="RATE-IMPLAUSIBLE",
            severity="critical",
            headline=f"Event rate of {r.events_per_min:.0f}/min is far above what real "
                     f"junctions produce",
            evidence=[
                f"{r.events} events in {r.duration_s:.0f} s",
                f"{r.events_per_min/PLAUSIBLE_MAX_PER_MIN:.0f}× the rate a busy urban "
                f"junction plausibly generates",
                f"{r.severe_events}/{r.events} have TTC under 0.5 s",
            ],
            recommendation=(
                "Treat the log as unusable for safety inference until the rate falls to "
                "single digits per hour. Apply the stationary-vehicle gate and zone "
                "scoping first — they remove whole classes of false positive without "
                "touching the thresholds, so genuine conflicts are preserved."),
        ))
    elif r.events_per_min > PLAUSIBLE_MAX_PER_MIN:
        out.append(Finding(
            code="RATE-HIGH",
            severity="major",
            headline=f"Event rate of {r.events_per_min:.1f}/min is above the plausible band",
            evidence=[f"{r.events} events in {r.duration_s:.0f} s"],
            recommendation=(
                "Tighten distance before TTC — distance is the cheaper filter and is "
                "applied first. Review a sample against the annotated video before "
                "tightening further, so recall is not traded away silently."),
        ))

    if r.repeat_ratio > 2.0:
        out.append(Finding(
            code="COOLDOWN-SHORT",
            severity="major",
            headline=f"Each encounter is logging {r.repeat_ratio:.1f} times on average",
            evidence=[f"{r.events} events across only {r.distinct_pairs} distinct pairs"],
            recommendation=(
                f"Raise cooldown_frames so one encounter yields one row. A pair stays "
                f"within threshold for roughly the time it takes to pass, so the cooldown "
                f"should cover that — try {int(r.repeat_ratio*40)} frames."),
        ))

    if r.ttc_median is not None and r.ttc_p10 is not None:
        # If the whole TTC distribution is jammed against the threshold, the
        # threshold is choosing the events rather than the physics.
        if r.ttc_median > 0 and r.severe_events/max(r.events, 1) < 0.15:
            out.append(Finding(
                code="TTC-SHALLOW",
                severity="advisory",
                headline="Few events are severe; most sit just inside the threshold",
                evidence=[
                    f"median TTC {r.ttc_median:.2f} s",
                    f"only {r.severe_events} of {r.events} below 0.5 s",
                ],
                recommendation=(
                    "Rank by severity rather than filtering by it: report the TTC "
                    "distribution and triage the tail. A count alone hides whether a "
                    "junction has many mild encounters or a few dangerous ones."),
            ))

    if events:
        cyc = sum(1 for e in events if e.get("vru_category") == "cyclist")
        share = cyc/len(events)
        if share > 0.25:
            out.append(Finding(
                code="CYCLIST-EXPOSED",
                severity="major",
                headline=f"Cyclists are in {share*100:.0f}% of conflicts despite being a "
                         f"small share of traffic",
                evidence=[
                    f"{cyc} of {len(events)} events involve a cyclist",
                    f"mean cyclist count in frame {r.mean_counts['cyclist']:.2f}",
                ],
                recommendation=(
                    "Conflict share far above traffic share points to a lane-geometry "
                    "problem rather than behaviour. Check whether the cycle lane ends "
                    "or narrows upstream of the conflict location, and consider a "
                    "protected lane or an advance stop box."),
            ))

    if r.metric_events == 0 and r.events > 0:
        out.append(Finding(
            code="UNCALIBRATED",
            severity="major",
            headline="Distances are in pixels, so this junction cannot be compared to any other",
            evidence=["no event carries a metric distance",
                      "thresholds are specific to this camera's position and lens"],
            recommendation=(
                "Enable self-calibration. Thresholds then transfer between cameras "
                "and results become comparable across a network, which is what makes "
                "ranking junctions possible at all."),
        ))

    return sorted(out, key=lambda f: f.rank)


# ── cross-clip comparison ───────────────────────────────────────────────
def rank_sites(reports: Sequence[ClipReport]) -> List[ClipReport]:
    """Order sites by Conflict Rate Index — conflicts per 1000 pair-seconds
    of exposure. Sites with no measurable exposure sort last."""
    return sorted(
        reports,
        key=lambda r: (r.conflict_rate_index is None, -(r.conflict_rate_index or 0)),
    )


def format_report(r: ClipReport) -> str:
    lines = [
        f"── {r.name} " + "─"*max(0, 58-len(r.name)),
        f"   {r.duration_s:.0f}s · {r.frames} frames · "
        f"mean {r.mean_counts['vehicle']:.1f} veh / "
        f"{r.mean_counts['pedestrian']:.1f} ped / {r.mean_counts['cyclist']:.2f} cyc",
        f"   {r.events} events ({r.events_per_min:.1f}/min) across {r.distinct_pairs} pairs",
        f"   exposure {r.exposure_pair_seconds:.0f} pair-seconds"
        + (f" · CRI {r.conflict_rate_index:.1f}" if r.conflict_rate_index is not None else ""),
    ]
    if r.ttc_median is not None:
        lines.append(f"   TTC median {r.ttc_median:.2f}s · {r.severe_events} under 0.5s")
    for f in r.findings:
        lines.append(f"   [{f.severity.upper():8s}] {f.code}: {f.headline}")
        for e in f.evidence:
            lines.append(f"              · {e}")
        lines.append(f"              → {f.recommendation}")
    return "\n".join(lines)
