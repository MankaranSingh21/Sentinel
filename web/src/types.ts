/** Shape of report.json — the payload emitted by the pipeline's build script.
 *  Every number in the site comes from here, read out of the run logs rather
 *  than transcribed by hand. */

export type Severity = "critical" | "major" | "advisory";
export type Category = "vehicle" | "pedestrian" | "cyclist";

export interface Finding {
  code: string;
  severity: Severity;
  headline: string;
  evidence: string[];
  recommendation: string;
}

/** Present when the ground plane was solved; `solved: false` carries the
 *  diagnostics explaining why it was refused. */
export type Calibration =
  | {
      solved: true;
      horizon_y: number;
      camera_height_m: number;
      focal_px: number;
      /** "walking-speed" when timed from pedestrians, "assumed-fov" when the
       *  scene gave too few tracked walkers and a 60-degree lens was assumed. */
      focal_source: string;
      people: number;
      samples: number;
      r2: number;
      confidence: "low" | "medium" | "high";
      frame: number | null;
    }
  | { solved: false; diagnostics: string };

export interface ConflictPoint {
  x: number;
  y: number;
  ttc: number;
  cat: Category;
}

export interface SeriesPoint {
  /** seconds into the clip */
  t: number;
  v: number;
  p: number;
  c: number;
}

export interface Site {
  key: string;
  label: string;
  city: string;
  cam: string;
  note: string;
  author: string;
  licence: string;
  url: string;

  frames: number;
  duration_s: number;
  mean_counts: Record<Category, number>;
  exposure_pair_seconds: number;

  events: { baseline: number; gates: number; final: number };
  rate_per_min: { baseline: number; gates: number; final: number };

  /** Conflicts per 1000 pair-seconds of exposure. Only comparable between
   *  sites whose camera actually calibrated. */
  cri: number | null;
  distinct_pairs: number;
  repeat_ratio: number;
  ttc_median: number | null;
  ttc_all: number[];
  severe: number;
  dist_m_median: number | null;
  metric_events: number;

  calibration: Calibration | null;
  rejections: Record<string, number>;
  conflict_points: ConflictPoint[];
  series: SeriesPoint[];
  event_times: number[];
  findings: Finding[];
}

export interface Report {
  sites: Site[];
  ranked: string[];
  totals: { baseline: number; gates: number; final: number };
  total_duration_s: number;
  total_frames: number;
  generated_from: string;
}
