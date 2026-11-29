"""
calibration.py
Recovers a metric ground plane from the footage itself — no survey, no
checkerboard, no manual measurement of the scene.

Why this exists
---------------
Everything downstream of the tracker measures distance in pixels, and
pixels are not metres: because of perspective, an 80 px gap is roughly
2 m at the kerb and roughly 8 m at the far end of the road. That makes
`distance_threshold_px` specific to one camera at one angle, which is
the single biggest obstacle to deploying this on more than one feed.

How it works
------------
Two priors about people, both stable enough to calibrate against:

1. **Adults are about 1.7 m tall.** For a camera viewing a ground plane,
   an upright object of fixed height H standing at image row `y` has an
   image height that is *linear* in `y`, and falls to zero at the horizon:

       h(y) = (y - horizon_y) * H / camera_height

   So regressing observed pedestrian box heights against the row their
   feet sit on recovers both the horizon and the camera's height above
   the road. Neither needs to be known in advance.

2. **People walk at about 1.35 m/s.** Lateral ground distance is metric
   once camera height is known, but *depth* additionally needs the focal
   length. Searching for the focal length that makes the median observed
   walking speed come out at 1.35 m/s pins down the last unknown.

The result is a ground plane good enough to express thresholds in metres
and seconds, which transfer between cameras. It is not survey-grade — it
assumes a level road, no camera roll, and a population of ordinary adult
pedestrians — and it reports a confidence so callers can refuse to use a
bad fit rather than trusting one silently.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
import math

import numpy as np

PEDESTRIAN_HEIGHT_M = 1.70
WALKING_SPEED_MPS = 1.35


@dataclass
class GroundPlane:
    """A metric ground plane recovered from the scene."""
    horizon_y: float          # image row where the road plane vanishes
    camera_height_m: float    # camera's height above the road
    focal_px: float
    principal_x: float
    frame_size: Tuple[int, int]
    samples: int              # pedestrian observations behind the fit
    distinct_tracks: int      # independent people the fit rests on
    height_fit_r2: float      # quality of the height-vs-row regression
    speed_median_mps: float   # median walking speed after solving focal
    focal_source: str = "walking-speed"   # or "assumed-fov"

    @property
    def confidence(self) -> str:
        # Lateral ground distance depends only on camera height, so it is
        # exact either way. Depth scales with focal length — so when focal
        # is assumed rather than measured, depth carries real error and the
        # fit must never be reported as high confidence.
        # Confidence rests on how many *independent people* the fit saw,
        # not on the raw row count: rows are deliberately sub-sampled to
        # stop one long track dominating, so counting them would penalise
        # exactly the sampling that makes the fit trustworthy.
        if self.distinct_tracks < 6 or self.height_fit_r2 < 0.35:
            return "low"
        if self.focal_source == "assumed-fov":
            return "medium"
        if self.distinct_tracks < 15 or self.height_fit_r2 < 0.6:
            return "medium"
        return "high"

    def pixels_per_metre(self, y: float) -> float:
        """Vertical scale at image row `y`. Grows toward the camera."""
        return max(y - self.horizon_y, 1e-6) / self.camera_height_m

    def to_ground(self, x: float, y: float) -> Optional[Tuple[float, float]]:
        """Map a ground-contact pixel to (lateral, depth) metres.

        Returns None above the horizon, where the ray never meets the road.
        """
        d = y - self.horizon_y
        if d <= 1e-6:
            return None
        depth = self.focal_px * self.camera_height_m / d
        lateral = (x - self.principal_x) * self.camera_height_m / d
        return (lateral, depth)

    def ground_distance(self, p1: Sequence[float], p2: Sequence[float]) -> Optional[float]:
        """Straight-line distance in metres between two ground-contact points."""
        a, b = self.to_ground(*p1), self.to_ground(*p2)
        if a is None or b is None:
            return None
        return math.hypot(a[0]-b[0], a[1]-b[1])

    def describe(self) -> str:
        return (f"horizon y={self.horizon_y:.0f}px · camera {self.camera_height_m:.1f} m "
                f"· f={self.focal_px:.0f}px ({self.focal_source}) · {self.distinct_tracks} people"
                f"/{self.samples} samples · R²={self.height_fit_r2:.2f} · "
                f"{self.confidence} confidence")


def _theil_sen(x: np.ndarray, y: np.ndarray, max_pairs: int = 20000) -> Tuple[float, float]:
    """Median-of-slopes line fit. Chosen over least squares because the
    samples are contaminated in a very specific way — merged boxes over
    groups, and boxes clipped by the frame edge — which produces one-sided
    outliers that a squared-error fit would chase."""
    n = len(x)
    rng = np.random.default_rng(0)
    if n*(n-1)//2 > max_pairs:
        i = rng.integers(0, n, max_pairs)
        j = rng.integers(0, n, max_pairs)
        keep = i != j
        i, j = i[keep], j[keep]
    else:
        i, j = np.triu_indices(n, k=1)
    dx = x[j] - x[i]
    ok = np.abs(dx) > 1e-9
    slopes = (y[j][ok] - y[i][ok]) / dx[ok]
    slope = float(np.median(slopes))
    intercept = float(np.median(y - slope*x))
    return slope, intercept


@dataclass
class _Track:
    rows: List[float] = field(default_factory=list)      # foot row per frame
    cols: List[float] = field(default_factory=list)      # foot column per frame
    heights: List[float] = field(default_factory=list)   # box height per frame
    frames: List[int] = field(default_factory=list)


class GroundPlaneCalibrator:
    """Accumulates pedestrian observations, then solves for the ground plane.

    Feed it the tracker output every frame; call `solve()` once enough of
    the scene has been seen. It is cheap enough to run during the normal
    pass over a clip, so calibration costs no extra decode.
    """

    def __init__(self, frame_size: Tuple[int, int], fps: float = 25.0,
                 pedestrian_class_id: int = 1, edge_margin: int = 6):
        self.frame_size = frame_size
        self.fps = fps if fps and fps > 0 else 25.0
        self.pedestrian_class_id = pedestrian_class_id
        self.edge_margin = edge_margin
        self.tracks: Dict[int, _Track] = {}

    def observe(self, tracker_output, frame_idx: int) -> None:
        w, h = self.frame_size
        m = self.edge_margin
        for xyxy, tid, cid in zip(tracker_output.xyxy,
                                  tracker_output.tracker_id,
                                  tracker_output.class_id):
            if int(cid) != self.pedestrian_class_id:
                continue
            x1, y1, x2, y2 = (float(v) for v in xyxy)
            # A box touching any frame edge is cut off, so its height is a
            # lower bound rather than a measurement. Those bias the fit
            # hard and there is no way to correct them after the fact.
            if x1 <= m or y1 <= m or x2 >= w-m or y2 >= h-m:
                continue
            box_h, box_w = y2-y1, x2-x1
            if box_h < 12 or box_w <= 0:
                continue
            # An upright person is markedly taller than wide; anything
            # squat is usually two people merged into one detection.
            if box_h/box_w < 1.4:
                continue
            t = self.tracks.setdefault(int(tid), _Track())
            t.rows.append(y2); t.cols.append((x1+x2)/2)
            t.heights.append(box_h); t.frames.append(frame_idx)

    # ── stage 1: horizon + camera height ────────────────────────────────
    MIN_SAMPLES = 20

    def _collect(self, stride: int, min_track_len: int):
        """Sub-sample track observations. Consecutive frames are near
        duplicates, so striding stops one long track dominating the fit."""
        rows, heights, tracks = [], [], 0
        for t in self.tracks.values():
            if len(t.rows) < min_track_len:
                continue
            tracks += 1
            for i in range(0, len(t.rows), stride):
                rows.append(t.rows[i]); heights.append(t.heights[i])
        return rows, heights, tracks

    def _solve_height(self) -> Optional[Tuple[float, float, float, int, int]]:
        # Prefer well-separated samples, but a quiet scene with only a
        # handful of pedestrians should still calibrate rather than fail
        # outright — so loosen the sampling until there is enough to fit.
        rows: List[float] = []
        heights: List[float] = []
        ntracks = 0
        for div, min_len in ((2, 5), (4, 4), (8, 3), (16, 2)):
            rows, heights, ntracks = self._collect(max(1, int(self.fps//div)), min_len)
            if len(rows) >= self.MIN_SAMPLES:
                break
        if len(rows) < self.MIN_SAMPLES:
            return None

        x = np.asarray(rows, float); y = np.asarray(heights, float)
        slope, intercept = _theil_sen(x, y)
        if slope <= 1e-9:
            return None

        # one robust re-fit after discarding gross outliers
        pred = slope*x + intercept
        resid = np.abs(y - pred)
        keep = resid < 2.5*max(np.median(resid), 1e-6)
        if keep.sum() >= self.MIN_SAMPLES:
            x, y = x[keep], y[keep]
            slope, intercept = _theil_sen(x, y)
            if slope <= 1e-9:
                return None

        horizon_y = -intercept/slope          # height falls to zero at the horizon
        camera_height = PEDESTRIAN_HEIGHT_M/slope
        pred = slope*x + intercept
        ss_res = float(np.sum((y-pred)**2))
        ss_tot = float(np.sum((y-np.mean(y))**2)) or 1e-9
        return horizon_y, camera_height, max(0.0, 1-ss_res/ss_tot), len(x), ntracks

    # ── stage 2: focal length from walking speed ────────────────────────
    def _median_speed(self, horizon_y: float, cam_h: float, focal: float) -> Optional[float]:
        cx = self.frame_size[0]/2
        speeds = []
        for t in self.tracks.values():
            if len(t.rows) < int(self.fps):        # at least a second of walking
                continue
            pts, fr = [], []
            for row, col, f in zip(t.rows, t.cols, t.frames):
                d = row - horizon_y
                if d <= 1e-6:
                    continue
                pts.append(((col-cx)*cam_h/d, focal*cam_h/d)); fr.append(f)
            if len(pts) < 2:
                continue
            span = (fr[-1]-fr[0])/self.fps
            if span < 0.6:
                continue
            # net displacement over the track, not summed frame-to-frame:
            # box jitter inflates a per-frame sum badly at this scale
            dist = math.hypot(pts[-1][0]-pts[0][0], pts[-1][1]-pts[0][1])
            v = dist/span
            if 0.15 < v < 4.0:                     # discard loiterers and glitches
                speeds.append(v)
        return float(np.median(speeds)) if len(speeds) >= 5 else None

    def _solve_focal(self, horizon_y: float, cam_h: float) -> Optional[float]:
        """Recover focal length from the walking-speed prior, per track, in closed form.

        The obvious shortcut — assume measured speed scales with focal and
        take one ratio — is only valid when people walk straight toward or
        away from the camera. Lateral ground displacement does not depend on
        focal at all; only the depth term does. So any sideways component
        makes that ratio over-estimate focal, and with it every depth and
        every metric distance. Against synthetic crowds of known geometry
        the error was +5% at a 30 degree walk angle and +27% at 80, while
        still reporting a plausible median speed — a silent failure.

        Solving it properly needs no search. For one track, lateral
        displacement ``L`` is fixed and depth displacement is ``focal * G``
        for a focal-independent ``G``, so the prior

            hypot(L, focal*G) / span == WALKING_SPEED_MPS

        rearranges to a closed form for focal. Taking the median across
        tracks keeps it robust to the few whose displacement is mostly
        noise. A track whose lateral motion alone already exceeds walking
        pace cannot satisfy the prior at any focal and is skipped; if none
        survive, focal is genuinely unconstrained and the caller falls back
        to an assumed field of view.
        """
        cx = self.frame_size[0]/2
        estimates: List[float] = []

        for tr in self.tracks.values():
            if len(tr.rows) < int(self.fps):          # need ~a second of walking
                continue
            span = (tr.frames[-1] - tr.frames[0])/self.fps
            if span < 0.6:
                continue

            d0, d1 = tr.rows[0] - horizon_y, tr.rows[-1] - horizon_y
            if d0 <= 1e-6 or d1 <= 1e-6:              # above the horizon
                continue

            # lateral is metric already; depth is metric per unit focal
            lateral = (tr.cols[-1] - cx)*cam_h/d1 - (tr.cols[0] - cx)*cam_h/d0
            g = cam_h*(1.0/d1 - 1.0/d0)

            target = WALKING_SPEED_MPS*span
            if abs(g) < 1e-9:                         # no depth change: no information
                continue
            if abs(lateral) >= target:                # lateral alone is already too fast
                continue
            estimates.append(math.sqrt(target*target - lateral*lateral)/abs(g))

        if len(estimates) < 5:
            return None
        focal = float(np.median(estimates))
        if not math.isfinite(focal) or focal <= 0:
            return None

        # Clamping a wild estimate back into range would return an artefact
        # wearing a measurement's label. A focal outside this band implies a
        # field of view no traffic camera has (roughly 10 to 150 degrees),
        # which means the depth term was too weakly constrained to solve —
        # typically a scene where people cross the view rather than walk
        # down it, or where a poor horizon fit has corrupted the row
        # geometry. Say it is unconstrained and let the caller assume a
        # field of view instead, so `focal_source` stays truthful.
        lo, hi = self.frame_size[0]*0.3, self.frame_size[0]*6
        if not (lo <= focal <= hi):
            return None
        return focal

    @property
    def diagnostics(self) -> Dict[str, int]:
        """Why a fit did or did not happen — usable without re-running."""
        obs = sum(len(t.rows) for t in self.tracks.values())
        return {
            "pedestrian_tracks": len(self.tracks),
            "clean_observations": obs,
            "tracks_over_5_frames": sum(1 for t in self.tracks.values() if len(t.rows) >= 5),
        }

    def solve(self) -> Optional[GroundPlane]:
        stage1 = self._solve_height()
        if stage1 is None:
            return None
        horizon_y, cam_h, r2, n, ntracks = stage1
        if not (0.3 < cam_h < 60):                 # implausible mount height
            return None

        # Ground depth scales linearly with focal length, and so does
        # measured walking speed — so a single ratio solves it outright,
        # with a search only as a fallback for pathological inputs.
        assumed_fov_focal = self.frame_size[0]/(2*math.tan(math.radians(30)))
        solved = self._solve_focal(horizon_y, cam_h)
        if solved is None:
            # Either too few pedestrians were tracked long enough to time,
            # or their motion is essentially across the view, where depth
            # barely affects measured speed and focal is unconstrained.
            # Assume a 60° field of view and say so — lateral distance is
            # unaffected, and depth stays good to roughly a third.
            focal, focal_source = assumed_fov_focal, "assumed-fov"
        else:
            focal, focal_source = solved, "walking-speed"

        return GroundPlane(
            horizon_y=horizon_y,
            camera_height_m=cam_h,
            focal_px=focal,
            principal_x=self.frame_size[0]/2,
            frame_size=self.frame_size,
            samples=n,
            distinct_tracks=ntracks,
            height_fit_r2=r2,
            speed_median_mps=self._median_speed(horizon_y, cam_h, focal) or 0.0,
            focal_source=focal_source,
        )
