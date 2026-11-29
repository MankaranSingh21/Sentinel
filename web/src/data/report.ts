import raw from "./report.json";
import type { Report, Site } from "../types";

export const report = raw as unknown as Report;
export const sites: Site[] = report.sites;

export const siteByKey = (key?: string): Site | undefined =>
  sites.find((s) => s.key === key);

export const mediaFor = (key: string) => ({
  video: `/media/${key}.mp4`,
  still: `/media/${key}_still.jpg`,
});

/** Portrait source, so its conflict-point coordinates use a different frame. */
export const frameSize = (key: string) =>
  key === "gangtok" ? { w: 720, h: 1280 } : { w: 1280, h: 720 };

export const CAT_COLOR: Record<string, string> = {
  vehicle: "#4CC9F0",
  pedestrian: "#B5E853",
  cyclist: "#C77DFF",
};

/** Human labels for the conflict engine's rejection reasons. */
export const REJECTION_LABEL: Record<string, string> = {
  too_far: "Beyond distance threshold",
  vehicle_stationary: "Vehicle stationary (GATE-01)",
  not_approaching: "Not actually approaching (GATE-03)",
  cooldown: "Same pair, already logged",
  ttc_above_threshold: "TTC above threshold",
  separating: "Moving apart",
  above_horizon: "Above the horizon",
  out_of_scope: "Outside calibrated zone (GATE-02)",
};

export const pctDrop = (after: number, before: number) =>
  Math.round((1 - after / before) * 100);

export interface Chapter {
  slug: string;
  n: string;
  title: string;
  blurb: string;
}

/** Numbered because the argument genuinely is a sequence: the problem, the
 *  failure, the fix, the result, the product, the caveats. */
export const CHAPTERS: Chapter[] = [
  {
    slug: "surrogate",
    n: "01",
    title: "Crashes are too rare to manage a city with",
    blurb: "Why near-misses, not collisions, are the measurable thing.",
  },
  {
    slug: "scale",
    n: "02",
    title: "One threshold. Two opposite failures.",
    blurb: "The same 80 px flooded one camera and blinded another.",
  },
  {
    slug: "calibration",
    n: "03",
    title: "So the camera calibrates itself",
    blurb: "Recovering the road plane from the people already walking through the shot.",
  },
  {
    slug: "false-positives",
    n: "04",
    title: "Naming the false positives",
    blurb: "Three classes of impossible conflict, each killed by a rule.",
  },
  {
    slug: "results",
    n: "05",
    title: "What that did to the numbers",
    blurb: `${raw.totals.baseline} flagged conflicts down to ${raw.totals.final}, without touching a threshold.`,
  },
  {
    slug: "index",
    n: "06",
    title: "The number a city can actually buy",
    blurb: "Exposure-normalised ranking, and where conflicts cluster.",
  },
  {
    slug: "limits",
    n: "07",
    title: "What still does not work",
    blurb: "Stated plainly, including the tests this system fails.",
  },
];

export const chapterBySlug = (slug?: string) =>
  CHAPTERS.find((c) => c.slug === slug);
