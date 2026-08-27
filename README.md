# Sentinel — Urban Conflict Detection

Ranking road junctions by how close their users come to each other, from CCTV a city
already owns.

Collisions are too rare to manage a city with — a junction may wait years to accumulate
enough of them to prove it is dangerous. Near-misses happen constantly and precede the
same failures. Sentinel detects, tracks and classifies road users from ordinary camera
footage, measures every vehicle/pedestrian and vehicle/cyclist encounter, and produces a
ranked, evidence-backed list of what to fix.

**Live site:** _(Vercel URL once deployed)_ · **Live console:** `/console.html`

---

## What makes it different

Most traffic-vision systems count throughput. Three things here are aimed at safety
instead:

**1. The camera calibrates itself.** Conflict thresholds in pixels are meaningless across
cameras — 80 px is under a metre in a street-level view and most of a bus length in an
elevated one. `src/calibration.py` recovers the road plane from the footage alone, using
two priors about people: adults are about 1.7 m tall (so pixel height falls off linearly
with foot position, giving horizon and camera height), and people walk at about 1.35 m/s
(which pins the focal length). No survey, no checkerboard, no site visit. Thresholds then
transfer between cameras in metres and seconds.

On the trial footage it independently recovered **1.7 m** for a handheld street-level
camera and **12.0 m** for a view several floors up. Neither was supplied.

**2. Conflict Rate Index.** Raw counts rank busy junctions above dangerous ones. Conflicts
are divided by *exposure* — vehicle/vulnerable-road-user co-presence integrated over time
— so sites of different sizes compare fairly.

**3. The output is a recommendation.** `src/analysis.py` turns event logs into findings,
each carrying its evidence and a specific engineering action, so a recommendation can be
argued with rather than taken on faith.

## Result on real footage

Four openly licensed clips, four cities, four camera geometries, one configuration:

| Site | Footage | Baseline | + gates | + calibration |
|---|---:|---:|---:|---:|
| Yonge & Dundas, Toronto | 56.6 s | 155 | 123 | **38** |
| Chiang Mai Junction | 14.6 s | 28 | 18 | **19** |
| Shibuya Crossing, Tokyo | 90.0 s | 0 | 0 | **0** |
| 6th Mile, Gangtok | 45.3 s | 44 | 33 | **33** |
| **All sites** | **207 s** | **227** | **174** | **90 (−60%)** |

The 60% cut came from three rules, not from tightening thresholds — so genuine conflicts
were preserved. The largest single false-positive class was **pedestrians walking past
vehicles stopped at a red light**: relative velocity is non-zero, so time-to-collision is
finite, but the vehicle is in a queue and cannot move.

### Read this honestly

- Even after the reduction, three of four sites are **still flagged as implausible** by the
  project's own analysis module. This is a large improvement, not a finished detector.
- **Nothing has been validated against a human observer.** No ground-truth labelling
  exists for these clips, so precision and recall are unknown. Treat every count as a
  candidate list for review, not a safety statistic.
- Calibration **refused** the Gangtok camera (R² = 0.00 — a hill road breaks the flat-ground
  assumption). That is correct behaviour: the confidence gate rejects a bad fit rather than
  silently returning a wrong ground plane. That site is excluded from cross-site ranking.
- Shibuya returned zero conflicts because detection recall on a low-resolution night view
  is the binding constraint. A site that cannot be measured is reported as unmeasured,
  never as safe.

---

## Repository layout

```
Sentinel/
├── src/                    # the CV pipeline (Python)
│   ├── detector.py         # YOLOv8 wrapper, COCO -> vehicle/pedestrian/cyclist
│   ├── tracker.py          # ByteTrack via supervision, persistent IDs
│   ├── density.py          # per-category counts, global and per-zone
│   ├── calibration.py      # self-calibrating metric ground plane
│   ├── near_miss.py        # distance / closing speed / TTC conflict engine
│   ├── analysis.py         # exposure normalisation, finding generation
│   ├── visualizer.py       # annotated video output
│   └── pipeline.py         # entry point
├── web/                    # the React site (Vite + TypeScript)
│   ├── public/media/       # annotated clip excerpts and reference frames
│   ├── public/console.html # live operations console (standalone canvas app)
│   └── src/
├── data/fetch_footage.sh   # downloads the four evaluation clips
├── outputs/real/           # CSV logs — the evidence behind every figure
└── config.yaml             # thresholds, zones, calibration settings
```

## Running the pipeline

```bash
pip install -r requirements.txt
bash data/fetch_footage.sh
PYTHONPATH=. python3 -m src.pipeline --source data/yongedundas.mp4
```

Outputs an annotated video, a per-frame density log, and a near-miss event log. CPU-only
by default; set `model.device: cuda` in `config.yaml` for a GPU.

Key settings in `config.yaml`:

| Setting | Effect |
|---|---|
| `near_miss.distance_threshold_px` | Flag pairs closer than this (pixel mode) |
| `near_miss.ttc_threshold_seconds` | …and closing within this time-to-collision |
| `near_miss.min_vehicle_speed_px` | GATE-01 — ignore stationary vehicles |
| `near_miss.scope_zones` | GATE-02 — assess only inside named zones |
| `near_miss.require_approach` | GATE-03 — reject jitter-driven closing speed |
| `calibration.enabled` | Recover a metric ground plane mid-clip |
| `calibration.distance_threshold_m` | Metric threshold once calibrated |

All three gates default to **off**, so pixel-mode behaviour is unchanged unless requested.

## Running the site

```bash
cd web
npm install
npm run dev        # http://localhost:5173
npm run build      # production build into web/dist
```

## Deploying to Vercel

Import the GitHub repo at [vercel.com/new](https://vercel.com/new), then set:

| Field | Value |
|---|---|
| **Root Directory** | `web` |
| Framework Preset | Vite (detected automatically) |
| Build Command | `npm run build` |
| Output Directory | `dist` |

**Root Directory is the one setting that matters** — the repo root is the Python pipeline,
not the site. `web/vercel.json` handles SPA routing so deep links like `/clips/gangtok`
resolve, and sets long-lived cache headers on `/media`.

---

## Footage credits

All four clips come from Wikimedia Commons. **Two are share-alike**: any derivative you
publish — including annotated video — must carry the same licence and keep attribution.

| Clip | Author | Licence |
|---|---|---|
| Diagonal crosswalk, Yonge & Dundas, Toronto | Raysonho @ Open Grid Scheduler / Grid Engine | CC0 |
| Intersection with traffic, Chiang Mai, Thailand | Amada44 | CC BY-SA 4.0 |
| Shibuya Crossing, Tokyo | Emran Kassim, Nagoya | CC BY 2.0 |
| Traffic congestion, 6th Mile, Gangtok, Sikkim | Yatim Gurung | CC BY-SA 4.0 |

Annotated derivatives in `web/public/media/` inherit the licence of their source.

## Stack

YOLOv8n (pretrained COCO weights) · ByteTrack via `supervision` · OpenCV · NumPy ·
React 19 + Vite + TypeScript. CPU inference throughout — no GPU was used to produce any
result on this page.

`supervision` is pinned below 0.31 because `ByteTrack` is deprecated from 0.28 and removed
in 0.31; migrating to the standalone `trackers` package is outstanding work.
