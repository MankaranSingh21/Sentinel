# Validation report

Everything below was produced by running the tools in `tools/` against the code and
footage in this repository on 2026-11-28. Every number has its method beside it and a
file in this directory behind it. Where a claim could not be measured, it is listed as
unmeasured — nothing here is estimated, interpolated or assumed.

**The headline gap is still open.** The precision and recall of the conflict detector are
**not reported here, because they cannot be computed: no human conflict labels exist for
these clips.** What this work adds is (a) the apparatus that turns labels into those
figures (`src/evaluation.py`, `tools/label_conflicts.py`) and (b) real measurements of
every *other* stage, several of which test claims the project makes in README.md and
METHODOLOGY.md. Two of those claims came out weaker than stated; both are reported in
full below, and one — the reproducibility of the published configuration — came out
stronger than the repository suggested when this work started.

## Summary

| § | Claim tested | Verdict | Key number |
|---|---|---|---|
| 1 | Detection recall is the binding constraint on the night clip | **supported** | yolov8n reproduces 43% of yolov8s's boxes on shibuya vs 73–80% on the daytime clips |
| 2 | Self-calibration recovers the ground plane from footage alone | **supported** | camera height and horizon recovered with 0.0% / 0.0 px error on synthetic ground truth; 2.5% / 3 px under realistic noise |
| 2 | "Knowing when to abstain is a design goal" | **partly refuted** | a kinked road grade produces a 40% camera-height error and was adopted in 24 of 24 runs, 6 at `high` confidence |
| 2 | Focal length is pinned by the walking-speed prior | **qualified** | 6.4% bias even with perfect inputs, 22% when pedestrians walk across the view; the degeneracy guard fired in only 15 of 24 such runs |
| 3 | 1.7 m and 12 m recoveries; the hill camera was refused | **supported** | 1.76–1.80 m, 12.07 m reproduced; all 6 gangtok solves `low` confidence, R² ≤ 0.034 |
| 4 | (new) tracker output quality | **concern** | 42–78% of tracks live under 0.5 s, shorter than the velocity window TTC depends on |
| 5 | "No threshold was tightened, so sensitivity was not traded away" | **true but not decisive** | the same −60% is reachable by moving the distance threshold from 80 px to ~45–50 px |
| 6 | Shibuya is unmeasured, not safe | **supported** | the same config returns 0 events on yolov8n tracks and 6 on yolov8s tracks |
| 6a | `config.evaluated.yaml` is the configuration behind the published 90 | **verified** | replay gives 38/19/0/33 = 90, difference 0 on every clip |
| 7 | "No figure is typed in — every number traces to a log" | **supported, with a caveat** | 227 / 174 / 90 all match the logs; but only 7 of the 90 "+ calibration" events were measured in metres |
| — | Precision / recall / F1 of the conflict detector | **not measurable** | no human labels exist; apparatus delivered, no number invented |

---

## 1. Detection recall gap — the claim holds, and it is large

**Claim tested** (README.md): *"Shibuya returned zero conflicts because detection recall
on a low-resolution night view is the binding constraint."*

**Method.** Every 5th frame of each clip was run through yolov8n, yolov8s and yolov8m at
`config.yaml`'s own operating point (conf 0.35, IoU 0.5, CPU), dumped to JSONL
(`tools/dump_detections.py`), and the box sets matched per frame, per category, by
IoU ≥ 0.5 with one-to-one greedy assignment (`src.evaluation.compare_detections`).
Subsampling to every 5th frame was a compute decision and is recorded in each dump's
`.meta.json`; all three models saw exactly the same frames.

**The reference is a larger model, not ground truth**, so these are agreement rates, not
true recall. `recall_vs_reference` is the share of the larger model's boxes that yolov8n
also found; the yolov8s-vs-yolov8m row is the control for how much two models disagree in
general.

Frame counts below are frames holding at least one box in either set (every 5th frame of
each clip was processed: 283 / 73 / 450 / 227 frames).

| Clip | frames | yolov8n recall vs **s** | vs **m** | control: s vs m | yolov8n precision vs s |
|---|---:|---:|---:|---:|---:|
| yongedundas (1280×720, day) | 283 | **0.799** | 0.771 | 0.878 | 0.912 |
| chiangmai (1280×720, day) | 73 | **0.738** | 0.660 | 0.785 | 0.911 |
| gangtok (720×1280, day) | 227 | **0.728** | 0.676 | 0.842 | 0.927 |
| **shibuya (960×720, night)** | 436 | **0.431** | 0.455 | 0.765 | 0.854 |

Per category, yolov8n vs yolov8s:

| Clip | vehicle | pedestrian | cyclist |
|---|---:|---:|---:|
| yongedundas | 0.813 | 0.803 | **0.551** |
| chiangmai | 0.722 | 0.801 | — (no cyclists detected) |
| gangtok | 0.733 | 0.704 | — |
| shibuya | **0.352** | **0.462** | — |

**Findings.**

- On the night clip, yolov8n reproduces **35% of yolov8s's vehicle boxes and 46% of its
  pedestrian boxes**, against 70–81% on the three daytime clips. In absolute terms it
  finds 404 vehicle boxes where yolov8s finds 1025, and 1434 pedestrian boxes where
  yolov8s finds 2617. The control pair (s vs m) agrees at 0.765 on the same clip, so the
  night view is harder for everyone — but yolov8n is far below even that. **The project's
  claim that detection recall is the binding constraint on Shibuya is supported.**
- **Cyclists are the weakest category** everywhere they appear: 0.551 agreement on
  yongedundas, the only clip where any cyclist is detected at all. `src/analysis.py`
  emits a `CYCLIST-EXPOSED` finding when cyclists exceed 25% of conflicts; that finding
  rests on the detector's least reliable class.
- yolov8n's *precision* against the larger models stays high (0.85–0.93), so its errors
  are overwhelmingly misses rather than spurious boxes.

Files: `detection_gap.csv`, `detection_gap.json`, `detections/*.jsonl` (+ `.meta.json`).

---

## 2. Calibration against synthetic ground truth — exact where its assumptions hold, and it does not detect when they don't

**Claim tested** (METHODOLOGY.md §3.3 and §5): that the self-calibrator recovers horizon,
camera height and focal length from footage alone, and that *"knowing when to abstain is a
design goal"*.

**Method.** Calibration is the one stage whose ground truth can be constructed. Synthetic
pedestrians of known height, walking at known speed on a known ground plane, are projected
through a known pinhole camera; the resulting boxes are fed to `GroundPlaneCalibrator` and
the recovered parameters compared with the generating ones. Six camera geometries (1.7 m
to 12 m mounting height, 700–2000 px focal, landscape and portrait) × 7 conditions × 4
random seeds = 168 runs. Ground-distance error is measured end-to-end: random true ground
point pairs are projected with the true camera and measured back through the recovered
plane — the number the conflict threshold actually depends on.
(`tools/measure_calibration.py`)

| Condition | runs | adopted by pipeline | camera-height error (median) | horizon error | focal error | **ground-distance error** |
|---|---:|---:|---:|---:|---:|---:|
| `ideal` (exact 1.7 m / 1.35 m/s) | 24 | 24 | **0.0%** | **0.0 px** | 6.4% | 5.3% |
| `realistic` (height sd 0.07 m, speed sd 0.25 m/s, 2 px jitter) | 24 | 24 | **2.5%** | 3.0 px | 8.1% | **6.9%** |
| `depth_only` (walking toward/away) | 24 | 23 | 2.1% | 1.6 px | 6.5% | 4.6% |
| `lateral_only` (walking across view) | 24 | 24 | 2.0% | 2.4 px | **22.1%** | **15.8%** |
| `sloped_ground` (uniform 12% grade) | 24 | 24 | 3.2% | 4.2 px | 23.4% | **19.2%** |
| `broken_ground` (grade kinks at 30 m) | 24 | 24 | **40.2%** | **87 px** | 11.1% | **37.0%** |
| `few_people` (4 pedestrians) | 24 | **0** | — | — | — | — |

**Findings.**

- **The horizon and camera-height solve is exactly correct.** Under ideal inputs the
  recovered camera height and horizon row match the generating values to 0.000 relative
  error with R² = 1.000, across all six geometries. This is a genuine correctness proof of
  the project's headline mechanism, and it is the strongest positive result in this report.
- **Under realistic human variation the whole chain is good to about 7% in metres**
  (median ground-distance error 6.9%, camera height 2.5%, horizon 3 px). A 2.5 m conflict
  threshold therefore carries roughly ±0.17 m of calibration error — well inside the
  threshold's own arbitrariness.
- **Focal length is biased even in the ideal case (6.4%).** The solver assumes measured
  walking speed scales linearly with focal length and solves it as a single ratio, but
  only the *depth* component of motion scales with focal; the lateral component does not.
  With pedestrians walking in mixed directions the ratio therefore overshoots. Confirmed
  by condition contrast: the bias is smallest for `depth_only` and largest for
  `lateral_only` (22%), which is exactly the predicted pattern.
- **The degeneracy guard fires only about half the time.** For purely lateral motion the
  focal length is genuinely unconstrained, and `calibration.py` is supposed to notice and
  fall back to an assumed 60° field of view. It did so in 15 of 24 `lateral_only` runs;
  in the other 9 it reported `focal_source="walking-speed"` and returned a focal length
  that is essentially the probe value. The guard's test (`lateral_only >= 1.35 m/s`) sits
  exactly on the walking-speed prior, so noise decides it.
- **The confidence gate does not detect non-flat ground.** This is the clearest negative
  result here. A uniform 12% grade is silently absorbed into the fit — R² stays at 0.98
  and confidence is reported `high` in 20 of 24 runs — while ground distances are wrong by
  19%. A grade that *kinks* is worse: camera height off by 40% (up to 103%), horizon off
  by 87 px, ground distances off by 37%, and **24 of 24 runs were still adopted**, 6 of
  them at `high` confidence. METHODOLOGY.md attributes the Gangtok refusal to the
  flat-ground assumption being broken; §3 below shows the refusal is real, but this
  experiment shows the gate is not a slope detector, so the refusal cannot be credited to
  slope detection.
- **The evidence gate does work.** With only four pedestrians, 0 of 24 runs were adopted
  (21 `low` confidence, 3 outright refusals).

Files: `calibration_synthetic.csv` (168 rows), `calibration_synthetic_summary.json`.

---

## 3. Calibration on the real clips — the published figures reproduce; the refusal is real; stability is uneven

**Method.** Detection + ByteTrack was cached at full frame rate for all four clips
(`tools/cache_tracks.py`, yolov8n, `config.yaml` settings), then replayed into
`GroundPlaneCalibrator` on `src/pipeline.py`'s own schedule — solve every 100 frames from
frame 250, adopt the first fit whose confidence is not `low`
(`tools/measure_calibration_on_clips.py`). No ground truth exists for these cameras, so
this measures *stability and adoption*, not accuracy.

| Clip | solves attempted | returned | adopted at frame | camera height at adoption | final | R² | confidence | height range across all solves |
|---|---:|---:|---:|---:|---:|---:|---|---|
| yongedundas | 12 | 12 | 300 / 1414 | 1.76 m | **1.80 m** | 0.993 | high | 1.76–1.87 m (±6%) |
| chiangmai | 1 | 1 | 300 / 364 | 1.64 m | **1.64 m** | 0.973 | medium | single solve |
| shibuya | 20 | 18 | **1700 / 2250** | 12.00 m | **12.07 m** | 0.482 | medium | **11.2–45.1 m** |
| gangtok | 9 | 6 | **never** | — | 20.59 m (unused) | **0.000** | low | 9.9–44.9 m |

**Findings.**

- README's two headline recoveries reproduce from a fresh run: **1.7 m** for a
  street-level camera (measured 1.76–1.80 m on yongedundas, 1.64 m on chiangmai) and
  **12 m** for the elevated view (measured 12.07 m on shibuya). Neither was supplied to
  the solver.
- **The Gangtok refusal is genuine.** All 6 solves that returned came back `low`
  confidence with R² ≤ 0.034, so the pipeline never adopted a plane — matching the
  README's account of its behaviour. (§2 shows the gate is not detecting the hill as such;
  here it refuses because the height-vs-row fit has no explanatory power at all.)
- **Shibuya's 12 m is a late, weak fit.** The plane was only adopted at frame 1700 of 2250
  — 68% of the way through a 90 s clip — and intermediate solves ranged from 45.1 m down
  to 11.2 m before settling near 12 m from frame ~1100. The published 12 m is the
  converged value, but a shorter clip of the same camera would have produced a very
  different number or none at all.

Files: `calibration_on_clips.csv` (per solve attempt), `calibration_on_clips.json`.

---

## 4. Tracking stability — most tracks are too short to support a TTC estimate

**Method.** Computed from the cached ByteTrack output described above
(`tools/measure_tracking.py`). **ID switches are not reported**: that needs per-object
ground truth, which does not exist. What is reported is what the tracker output alone
supports. The table is the yolov8n caches (the production detector); the CSV also contains
the yolov8s caches for comparison.

| Clip | category | unique IDs | max concurrent | median lifetime | share < 0.5 s | share with re-ID gaps | new IDs/s |
|---|---|---:|---:|---:|---:|---:|---:|
| yongedundas | vehicle | 160 | 8 | 0.56 s | 48% | 57% | 2.83 |
| yongedundas | pedestrian | 483 | 19 | 0.48 s | 52% | 58% | 8.54 |
| yongedundas | cyclist | 12 | 3 | 1.02 s | 42% | 67% | 0.21 |
| chiangmai | vehicle | 71 | 11 | 0.68 s | 42% | 51% | 4.88 |
| chiangmai | pedestrian | 24 | 6 | 0.32 s | 54% | 42% | 1.65 |
| shibuya | vehicle | 85 | 6 | 0.24 s | 66% | 64% | 0.94 |
| shibuya | pedestrian | 308 | 9 | 0.20 s | 69% | 58% | 3.42 |
| gangtok | vehicle | 223 | 8 | 0.32 s | 60% | 47% | 4.93 |
| gangtok | pedestrian | 51 | 4 | 0.20 s | 78% | 37% | 1.13 |

**Findings.**

- **42–78% of all tracks live less than half a second.** `near_miss.py` estimates velocity
  over a 5-frame window (0.2 s) and derives TTC from it, so a large fraction of tracker
  output cannot support a meaningful closing-speed estimate at all. This is a measured
  constraint on the conflict engine's input quality, independent of any labelling.
- **Fragmentation is visible in the ID-to-occupancy ratio.** Gangtok issued 223 vehicle
  IDs in 45 s while never holding more than 8 vehicles in frame; Shibuya issued 308
  pedestrian IDs in 90 s with at most 9 pedestrians in frame at once. Some of that is
  genuine throughput, but at a median lifetime of 0.2–0.3 s most of it is not.
- **No gross ID teleportation was found.** Consecutive-frame centroid displacement, as a
  fraction of the track's own box diagonal, has median 0.013–0.050 and a maximum of 0.479
  across the four yolov8n caches — never exceeding half a box diagonal. (In the yolov8s
  caches exactly 1 step of 5 470 vehicle steps on yongedundas exceeds it.) The proxy finds
  essentially no evidence of IDs jumping between distant objects. It cannot see a switch
  between two adjacent objects, which is the common case, so this is a weak negative.
- **A better detector does not fix fragmentation.** Repeating the measurement on the
  yolov8s caches leaves the share of sub-0.5 s tracks between 48% and 77% — within a few
  points of yolov8n on every clip and category, up on some. The short-track problem is
  therefore the tracker and the scenes, not the detector's recall.

Files: `tracking_stability.csv`, `tracking_stability.json`.

---

## 5. Threshold sensitivity of the published count

**Claim tested** (METHODOLOGY.md §4): *"The reduction came entirely from the three rules
and metric thresholds — no distance or TTC threshold was tightened, so sensitivity was not
traded away."*

**Method.** The cached tracks were replayed through the real
`src.near_miss.NearMissTracker` at a range of thresholds and gate settings
(`tools/measure_conflict_sensitivity.py`). Counts are events, on the pipeline's own
definition.

Totals over all four clips, gates off, varying one threshold at a time:

| distance threshold | 40 px | 60 px | **80 px (shipped)** | 100 px | 120 px | 160 px |
|---|---:|---:|---:|---:|---:|---:|
| events | 64 | 159 | **227** | 306 | 394 | 526 |
| × shipped | 0.28 | 0.70 | 1.00 | 1.35 | 1.74 | 2.32 |

| TTC threshold | 0.5 s | 0.75 s | 1.0 s | **1.5 s (shipped)** | 2.0 s | 3.0 s |
|---|---:|---:|---:|---:|---:|---:|
| events | 118 | 160 | 194 | **227** | 246 | 263 |
| × shipped | 0.52 | 0.70 | 0.85 | 1.00 | 1.08 | 1.16 |

**Findings.**

- **The replay reproduces the published baseline exactly**: 155 / 28 / 0 / 44 events,
  total **227**, identical to the committed `outputs/real/*_nearmiss.csv` and to README's
  baseline column. The pipeline's baseline number is reproducible from a fresh run.
- **The count is strongly distance-elastic.** Moving the threshold ±25% (to 60 px / 100 px)
  moves the total by −30% / +35%, an elasticity of 1.3 on the four-clip total (0.3 to 1.6
  per clip, highest on yongedundas). The published −60% reduction (227 → 90) corresponds
  to what tightening the distance threshold alone to roughly 45–50 px would have produced
  (40 px gives 64 events, 60 px gives 159). The project's statement is literally true — the thresholds were not
  tightened — but the *magnitude* of the reduction is not by itself evidence that
  something principled happened, because an arbitrary threshold change can produce the
  same figure.
- TTC is a much weaker lever than distance (0.52× at a third of the shipped value, vs
  0.28× for distance), consistent with distance being applied first as the cheaper filter.
- Replaying the gates (at values of my choosing — see the note below) gives: stationary-vehicle
  gate −13%, require-approach gate −2%, both −16%, both + metric mode −56% (227 → 99,
  against the published −60% / 227 → 90).

**Note on the gate values used in the sweep.** When this sweep was run the repository
recorded no gate settings for the committed `B_gates_*` and `final` runs, so the gate rows
above use stated values of my own choosing (`min_vehicle_speed_px=1.0`,
`require_approach=True`, `distance_threshold_m=2.5`) and are *not* a reproduction of those
runs. A `config.evaluated.yaml` pinning the real values (`min_vehicle_speed_px=1.5`,
`require_approach: true`, `calibration.min_frames=200`, `distance_threshold_m=2.5`)
appeared in the repository while this work was in progress; §6a reports the result of
replaying *those* values, which is an exact reproduction.

Files: `conflict_sensitivity.csv`, `conflict_sensitivity.json`.

---

## 6. Does the detection gap change the answer? Yes — and it explains the Shibuya zero

**Method.** Detection + ByteTrack was cached at full frame rate a second time with
**yolov8s** (`tools/cache_tracks.py`), and both caches were replayed through the real
conflict engine at `config.yaml`'s unchanged thresholds
(`tools/measure_detector_effect.py`). Neither count is known to be correct — this bounds
the detector's influence on the published number, it does not measure accuracy.

| Clip | track rows n → s | baseline events n → s | ratio | + gates & metric mode n → s |
|---|---|---:|---:|---|
| yongedundas | 19 640 → 22 668 | 155 → **241** | 1.55× | 43 → 67 |
| chiangmai | 2 985 → 3 647 | 28 → **39** | 1.39× | 20 → 28 |
| **shibuya** | 8 224 → **16 644** | **0 → 6** | — | 0 → 5 |
| gangtok | 4 411 → 5 536 | 44 → **91** | 2.07× | 36 → 77 |
| **all four** | 35 260 → 48 495 | **227 → 377** | **1.66×** | 99 → 177 |

The last column uses the same self-chosen gate values as §5 (`min_vehicle_speed_px=1.0`),
not the pinned evaluation config, so its yolov8n figures are 99 rather than the published
90; the comparison between the two detector columns is unaffected.

**Findings.**

- **Shibuya's zero is a detector artefact, as the project claims.** The identical
  configuration that returns 0 events on yolov8n tracks returns 6 on yolov8s tracks, and
  yolov8s yields 2.02× as many tracked boxes on that clip. The README's "reported as
  unmeasured, never as safe" framing is correct, and now has a number behind it: the site
  is measurable with a bigger model, just not with this one.
- **The published counts are detector-specific to a factor of about 1.7.** Swapping
  yolov8n for yolov8s, changing nothing else, raises the four-clip baseline from 227 to
  377. Any absolute count or Conflict Rate Index from this pipeline should be read as
  conditional on yolov8n at conf 0.35.
- The direction is uniform — every clip produces more events with the better detector —
  which is consistent with §1's finding that yolov8n's errors are misses rather than
  spurious boxes.

---

## 6a. The pinned evaluation config reproduces the published 90 exactly

**Claim tested.** `config.evaluated.yaml` states that it holds the configuration behind
the published "+ calibration" column, reconstructed after the original scratch config was
lost. A reconstruction is a hypothesis, so it was run.

**Method.** The cached yolov8n tracker output was replayed through the real conflict engine
using exactly that file's values — `distance_threshold_px=80`, `ttc=1.5 s`,
`cooldown=30`, `min_vehicle_speed_px=1.5`, `require_approach: true`, `scope_zones: []`,
calibration enabled with `min_frames=200`, `retry_every=100`,
`distance_threshold_m=2.5` — and the counts compared with the committed
`outputs/real/final/` logs (`tools/verify_evaluated_config.py`).

| Clip | replay | committed / published | difference | metric-mode events (replay / log) |
|---|---:|---:|---:|---|
| yongedundas | 38 | 38 | **0** | 5 / 5 |
| chiangmai | 19 | 19 | **0** | 2 / 2 |
| shibuya | 0 | 0 | **0** | 0 / 0 |
| gangtok | 33 | 33 | **0** | 0 / 0 |
| **total** | **90** | **90** | **0** | 7 / 7 |

**Finding.** Exact agreement on all four clips, and the metric/pixel split matches too
(7 of 90 events measured in metres, §7). The pinned configuration is therefore verified,
not merely asserted, and the published "+ calibration" column is now reproducible from the
repository. The reproduction reuses cached detection and tracking rather than re-decoding
the video, so it confirms the conflict-engine stage end to end given identical detections;
the detection stage's own reproducibility is covered in §8.

Files: `evaluated_config_reproduction.csv`, `evaluated_config_reproduction.json`.

---

## 7. Traceability audit of the published numbers

**Claim tested** (METHODOLOGY.md §2): *"No figure is typed in… any number on the page can
be checked against its source."*

**Method.** Recount the committed `outputs/real/` event logs and compare with the table
published in README.md (`tools/audit_committed_logs.py`). This audits chain of custody
only — it says nothing about whether any logged event is a real conflict.

| Stage | log total | README total | match |
|---|---:|---:|---|
| baseline | 227 | 227 | yes |
| + gates | 174 | 174 | yes |
| + calibration (`final/`) | 90 | 90 | yes |

All 12 per-clip figures match their logs as well; there are no discrepancies. The
intermediate `C_metric_*` logs total 93 and are not the published figures — the `final/`
directory is.

**But the composition of the headline number is not what the column label suggests.**

| Clip | final events | measured in **metres** | first metric-mode event | events/1000 frames before → after metric mode |
|---|---:|---:|---:|---|
| yongedundas | 38 | **5** | frame 318 of 1414 | 103.8 → 4.6 |
| chiangmai | 19 | **2** | frame 249 of 364 | 68.3 → 17.4 |
| shibuya | 0 | 0 | never fired | — |
| gangtok | 33 | **0** | calibration refused | — |

- **Only 7 of the 90 "+ calibration" events carry a metric distance at all.** The other 83
  were flagged in pixel mode, before calibration had accumulated enough pedestrians to
  solve. The `+ calibration` column therefore measures *"pixel mode for the first ~12 s,
  then metric mode"*, not a calibrated run.
- Within yongedundas the event rate falls 23-fold at the frame metric mode engages
  (103.8 → 4.6 events per 1000 frames). That is the strongest signal in the committed logs
  that metric thresholds suppress false positives — **but the switch frame is not a
  controlled intervention**: traffic composition changes over a clip, and a signal phase
  change could produce the same signature. It should be read as suggestive, not causal.
  The clean version of this experiment — calibrate on the first pass, then re-run the whole
  clip in metric mode from frame 0 — has not been run.

Files: `committed_log_audit.csv`, `committed_log_audit.json`.

---

## 8. Reproducibility and environment

- **Detection is deterministic.** Two independent yolov8n runs over the same 73 frames of
  chiangmai produced byte-identical JSONL dumps. Replays from a cached track dump are
  deterministic by construction.
- **Baseline conflict counts reproduce exactly** from a fresh detection + tracking +
  conflict pass (§5): 227 events, matching the committed logs.
- **The `+ calibration` run reproduces exactly** (90 events, per-clip 38/19/0/33) when
  replayed with the pinned `config.evaluated.yaml` (§6a). The intermediate `+ gates`
  column has no pinned configuration of its own and was not reproduced.
- **Environment defect found.** The miniforge `site-packages` install is corrupted: ten
  module files have been renamed by a file-sync tool (e.g.
  `ultralytics/utils/__init__ 2.14.41 PM.py` with the canonical `__init__.py` missing),
  which makes `import ultralytics` fail outright. I did not modify `site-packages`; all
  runs here used a repaired shadow copy of `ultralytics`, `filelock` and `joblib` on
  `PYTHONPATH`. Anyone re-running these tools will hit the same import error until the
  install is repaired (`pip install --force-reinstall ultralytics filelock joblib`).
- Measurement commands, in order:

```bash
# cache detection+tracking once per clip (full frame rate)
PYTHONPATH=. python3 -W ignore tools/cache_tracks.py --source data/<clip>.mp4 \
    --out outputs/validation/tracks/<clip>_yolov8n.jsonl
# detector dumps for the gap measurement (stride 5, three model sizes)
PYTHONPATH=. python3 -W ignore tools/dump_detections.py --source data/<clip>.mp4 \
    --weights yolov8s.pt --stride 5 --out outputs/validation/detections/<clip>_yolov8s.jsonl
# the measurements
PYTHONPATH=. python3 -W ignore tools/measure_detection_gap.py
PYTHONPATH=. python3 -W ignore tools/measure_calibration.py --repeats 4
PYTHONPATH=. python3 -W ignore tools/measure_calibration_on_clips.py --tracks outputs/validation/tracks/*_yolov8n.jsonl
PYTHONPATH=. python3 -W ignore tools/measure_tracking.py --tracks outputs/validation/tracks/*.jsonl
PYTHONPATH=. python3 -W ignore tools/measure_conflict_sensitivity.py --tracks outputs/validation/tracks/*_yolov8n.jsonl
PYTHONPATH=. python3 -W ignore tools/measure_detector_effect.py
PYTHONPATH=. python3 -W ignore tools/audit_committed_logs.py
PYTHONPATH=. python3 -W ignore tools/verify_evaluated_config.py --config config.evaluated.yaml
PYTHONPATH=. python3 -W ignore tools/selftest_evaluation.py   # 23 assertions on the evaluator
```

---

## 9. What remains unmeasured, and why

Listed plainly, because each of these is a number the project would like to quote and
cannot:

1. **Precision, recall and F1 of the conflict detector.** Requires human labels. None
   exist. `src/evaluation.py` will compute them the moment a labels file exists, and
   `tools/label_conflicts.py` is the tool for producing one; neither invents a label, and
   no figure is reported here. This is still the project's biggest gap.
2. **Absolute detection recall.** §1 measures agreement with a larger model, which is a
   proxy. True recall needs human-drawn boxes on a sample of frames. A box only yolov8s
   finds may be a real road user or its own false positive; this work cannot tell which.
3. **Calibration accuracy on the real cameras.** §2 proves correctness against synthetic
   ground truth and §3 measures stability on the real clips, but no surveyed distance
   exists for any of the four sites, so the recovered 1.8 m / 12.1 m cannot be checked
   against reality. A single measured distance in one scene (a crosswalk stripe spacing,
   a known vehicle width) would convert §3 from stability into accuracy cheaply.
4. **ID switches, MOTA, IDF1.** Require per-object ground truth. §4 reports proxies and
   says so.
5. **Whether the TTC values are physically right.** TTC depends on tracked velocity, and
   §4 shows most tracks are shorter than the velocity window. The error this induces in
   TTC is not quantified — it would need either labels or a synthetic trajectory harness
   analogous to §2 (a reasonable next piece of work: it is measurable without a human).
6. **Whether the Conflict Rate Index ranks sites correctly.** Ranking validity needs an
   external criterion — collision records, or an expert ranking of the four sites. Neither
   exists here.
7. **The published `+ gates` column.** `config.evaluated.yaml` pins the final
   configuration and it reproduces exactly (§6a), but the intermediate gates-only run has
   no pinned configuration, so that one column of the published table remains
   unreproduced.
8. **Severity classification.** `analysis.py` treats TTC < 0.5 s as severe; nothing
   validates that threshold against observed outcome severity.

## 10. Files in this directory

| File | What it holds |
|---|---|
| `REPORT.md` | this document |
| `detection_gap.csv` / `.json` | §1 — per clip, per category, per model pair |
| `detections/*.jsonl` (+ `.meta.json`) | raw per-frame detections for each model, stride 5 |
| `calibration_synthetic.csv` / `_summary.json` | §2 — 168 synthetic-geometry runs |
| `calibration_on_clips.csv` / `.json` | §3 — every solve attempt on the real clips |
| `tracking_stability.csv` / `.json` | §4 — lifetimes, churn, re-ID gaps, step ratios |
| `conflict_sensitivity.csv` / `.json` | §5 — threshold sweeps and gate ablations |
| `detector_effect_on_conflicts.csv` / `.json` | §6 — yolov8n vs yolov8s on the conflict count |
| `evaluated_config_reproduction.csv` / `.json` | §6a — replay of `config.evaluated.yaml` vs the committed logs |
| `committed_log_audit.csv` / `.json` | §7 — published numbers vs committed logs |
| `tracks/*.jsonl` (+ `.meta.json`) | cached ByteTrack output, full frame rate, yolov8n and yolov8s |
| `labels/SCHEMA_example_labels.json` | the labels format, with example rows — **not ground truth** |

Tooling that produced all of it: `src/evaluation.py` (matching and metrics),
`tools/label_conflicts.py` (human labelling), `tools/cache_tracks.py`,
`tools/dump_detections.py`, `tools/track_cache.py`, `tools/measure_*.py`,
`tools/audit_committed_logs.py`, `tools/verify_evaluated_config.py`,
`tools/selftest_evaluation.py`.
