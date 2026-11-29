# Sentinel — How It Works

A short explanation of how the system is built, what the method actually is, and what it
achieves. For the full project overview see [README.md](README.md); for the numbers behind
every claim, see the live site.

---

## 1. What the system is

Sentinel watches ordinary CCTV footage and measures **how close road users come to each
other** — then ranks junctions by that risk.

It does not wait for collisions. A junction may take years to accumulate enough crashes to
prove it is dangerous, and by then the proof has cost somebody their life. Near-misses
happen constantly at the same locations and precede the same failures, so they are the
signal worth measuring.

---

## 2. How the site is built

The website is not written by hand. It is the **last stage of the pipeline**, and every
figure on it is traced back to a log file:

```
footage (.mp4)
   ↓  src/pipeline.py            detect · track · calibrate · flag conflicts
CSV logs (outputs/real/)         density_log.csv · nearmiss_log.csv
   ↓  build_report.py            reads the logs, computes derived statistics
report.json                      one payload, ~47 KB
   ↓  web/ (React + Vite + TS)   typed against the payload schema
the site                         a page per clip, a page per analysis chapter
```

Three consequences of building it this way:

- **No figure is typed in.** If a threshold changes and the pipeline is re-run, the site
  updates itself. There is no opportunity for the slides and the code to disagree.
- **The clips on the site are the pipeline's own output** — every bounding box, track ID
  and conflict line was drawn by the system, not annotated by hand.
- **It is auditable.** The 26 CSV logs are committed to the repository, so any number on
  the page can be checked against its source.

The site is a routed React application (`react-router`), deployed on Vercel from the
`web/` directory. Annotated video is served as static assets rather than embedded, and the
live operations console is a standalone canvas page at `/console.html`.

---

## 3. The methodology

### 3.1 Six stages, one pass over the video

| Stage | What happens |
|---|---|
| **Ingest** | Decode frames with OpenCV |
| **Detect** | YOLOv8n on pretrained COCO weights; classes mapped to vehicle / pedestrian / cyclist |
| **Track** | ByteTrack assigns a persistent ID, so one car is never counted twice |
| **Calibrate** | Recover a metric ground plane from the footage itself (§3.3) |
| **Conflict** | Measure every vehicle ↔ pedestrian/cyclist pair (§3.2) |
| **Analyse** | Normalise by exposure, generate findings (§3.4) |

Calibration runs *inside* the same pass — it accumulates observations and hands the
conflict engine a ground plane mid-clip, so it costs no extra decode.

### 3.2 What counts as a near-miss

On every frame, each vehicle track is checked against each pedestrian and cyclist track:

1. **Distance** between the two tracked centroids.
2. **Closing speed** — relative velocity *projected onto the line joining them*. This
   matters: a vehicle travelling parallel to a pedestrian has a high relative velocity but
   a closing speed of roughly zero, and is not a conflict.
3. **Time-to-collision** — `TTC = distance ÷ closing speed`.

An event fires only when **distance and TTC are both under threshold**, with a per-pair
cooldown so a single encounter logs once rather than on every frame it qualifies.

### 3.3 The key idea: the camera calibrates itself

Measuring distance in **pixels** is the flaw that breaks conflict detection across
cameras. In a street-level view a person fills a third of the frame, so 80 px is under a
metre. In an elevated view the same person is 40 px tall, so 80 px is most of a bus
length. Running one unchanged threshold over four cameras produced **164 events per minute
on one and none at all on another** — the threshold was measuring how high the camera was
mounted, not how dangerous the junction was.

The fix uses two facts about people that hold almost everywhere:

- **Adults are about 1.7 m tall.** For a camera viewing a flat road, a person's height in
  pixels falls off linearly with the image row their feet are on, reaching zero at the
  horizon. Regressing height against foot position across many pedestrians recovers both
  the **horizon line** and the **camera's mounting height** — neither known in advance.
- **People walk at about 1.35 m/s.** Camera height alone fixes lateral distance but not
  depth, which also needs the lens. Solving for the focal length that makes the crowd's
  median walking pace come out right pins down the last unknown.

The result is a metric ground plane recovered with **no survey, no checkerboard and no
site visit**, so thresholds can be expressed in metres and seconds and mean the same thing
on every camera.

A robust (median-of-slopes) fit is used rather than least squares, because the samples are
contaminated in a specific way — boxes clipped at the frame edge, and groups of people
merged into one detection — which produces one-sided outliers that a squared-error fit
would chase.

### 3.4 Removing impossible conflicts

Calibration fixes scale. It does not fix conflicts that are geometrically valid but
physically impossible. Three rules, each found by reading real logs:

| Gate | Removes |
|---|---|
| `min_vehicle_speed_px` | A pedestrian passing traffic **queued at a red light**. Relative velocity is real, so TTC is finite — but the vehicle cannot move. On one camera this alone accounted for ~23,000 candidate pairs, about half of everything considered. |
| `scope_zones` | A pedestrian on a **distant footpath**, close in pixels and tens of metres away in reality. |
| `require_approach` | **Detector jitter** — a box wobbling a few pixels per frame is indistinguishable from motion. |

These are *rules*, not tighter thresholds: they encode physics, so genuine conflicts
survive untouched.

### 3.5 Making sites comparable

Raw conflict counts rank *busy* junctions above *dangerous* ones. So conflicts are divided
by **exposure** — vehicle and vulnerable-road-user co-presence integrated over time.

> **Conflict Rate Index** = conflicts per 1000 pair-seconds of co-presence.
> One vehicle sharing a scene with one pedestrian for one second is one pair-second.

A site with twice the traffic must produce twice the conflicts to score the same.

---

## 4. What this achieves

**Risk ranking without waiting for crashes.** A few hours of footage can rank a network
that crash statistics would take years to rank.

**Thresholds that transfer.** Because distances are metric, one setting configured once
works on cameras nobody has visited. This is what makes a network deployment possible
rather than a per-site tuning exercise.

**Zero new infrastructure.** It runs on existing CCTV, on CPU, with no GPU, no new
sensors, no roadside installation and no site survey. The cost of adding a site is
software configuration.

**Output that is a recommendation.** The analysis module emits findings that carry their
evidence and a specific action, so an engineer can argue with them rather than take them
on faith.

### Measured result

Across four cities, four camera geometries, ~207 seconds and 5,160 frames, one
configuration:

| | Baseline | + gates | + calibration |
|---|---:|---:|---:|
| Conflicts flagged | 227 | 174 | **101 (−56%)** |

The reduction came from the gates and metric thresholds — **no distance or TTC threshold
was tightened**, so sensitivity was not traded away. Measured honestly, though, most of it
is GATE-01 plus metric mode: GATE-02 was never active (no zones were defined) and GATE-03
is provably inert for tracks of equal age with no frame gaps.

> **Corrected 28 Nov 2026.** This table previously read 90 (−60%). A test found the
> focal-length solve assumed pedestrians walk straight toward the camera, inflating depth
> by up to 27% and therefore *under-counting* conflicts. `src/calibration.py` now solves
> focal per track in closed form; the corrected figure is 101 (−56%).

Calibration succeeded on **3 of 4 cameras**, independently recovering **1.7 m** for a
handheld street-level camera and **12 m** for a view several floors up. Neither was
supplied.

---

## 5. Honest status

- **Not yet validated against a human observer.** No ground-truth conflict labelling
  exists for these clips, so precision and recall are unknown. The apparatus now exists
  (`src/evaluation.py`, `tools/label_conflicts.py`); only the labels are missing.
- **The counts are detector-specific.** Swapping YOLOv8n for YOLOv8s moves the four-clip
  baseline from 227 to 377 and Shibuya from 0 to 6, so these are figures for *this*
  detector, not properties of the junctions. Every count should be read
  as a candidate list for review, not a safety statistic. Publishing those figures is the
  next milestone.
- **One camera was refused.** The fourth site is a hill road, which breaks the flat-ground
  assumption; the fit collapsed and the confidence gate rejected it rather than returning
  a wrong ground plane. That site falls back to pixel mode and is excluded from ranking.
  Knowing when to abstain is a design goal, not a gap.
- **Zero conflicts is not the same as safe.** One site returned no events because
  detection recall on a low-resolution night view is the binding constraint. It is
  reported as *unmeasured*, never as safe.

---

## 6. Reproducing it

```bash
pip install -r requirements.txt
bash data/fetch_footage.sh                                   # openly licensed clips
PYTHONPATH=. python3 -m src.pipeline --source data/yongedundas.mp4
```

```bash
cd web && npm install && npm run dev                         # the site, on localhost:5173
```

Thresholds, zones, gates and calibration settings all live in `config.yaml`. All three
gates default to **off**, so pixel-mode behaviour is unchanged unless explicitly enabled.
