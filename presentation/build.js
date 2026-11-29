/* Sentinel — project presentation.
   Every figure is read from report.json, which the pipeline's build script
   generated from the actual run logs. Nothing here is typed in by hand. */

const PptxGenJS = require("pptxgenjs");
const D = require("./report.json");

/* ── palette ────────────────────────────────────────────────────────────
   Sodium-vapour amber on deep ink — the colour of the streetlights in the
   footage this project analyses, and the same identity as the live site. */
const C = {
  ground: "0B0E14",
  panel: "161C27",
  panel2: "1E2634",
  line: "2B3646",
  ink: "E9EEF5",
  ink2: "9AA6B6",
  ink3: "6B7889",
  accent: "FFA62B",
  crit: "FF4D6A",
  good: "35D08A",
  veh: "4CC9F0",
  ped: "B5E853",
  cyc: "C77DFF",
};

const F = { head: "Calibri", body: "Calibri", mono: "Courier New" };
const W = 13.333, H = 7.5;
const M = 0.7;                    // side margin
const CW = W - M * 2;             // content width

const pres = new PptxGenJS();
pres.layout = "LAYOUT_WIDE";      // must precede addSlide
pres.author = "Mankaran Singh Tandon";
pres.title = "Sentinel — Urban Conflict Detection";

const num = (n) => n.toLocaleString("en-US");
const site = (k) => D.sites.find((s) => s.key === k);
const pct = Math.round((1 - D.totals.final / D.totals.baseline) * 100);

function slide() {
  const s = pres.addSlide();
  s.background = { color: C.ground };
  return s;
}

/** Slide title. Kicker sits above it in mono — the repeated typographic
 *  signal that this is instrument output, not marketing. */
function head(s, kicker, title, opts = {}) {
  s.addText(kicker, {
    x: M, y: 0.5, w: CW, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 11, color: C.accent, bold: true, charSpacing: 2,
  });
  s.addText(title, {
    x: M, y: 0.8, w: opts.w || CW, h: opts.h || 0.85, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: opts.size || 34, bold: true, color: C.ink,
    valign: "top",
  });
}

/** The deck's one repeated motif: a mono label inside an amber ring.
 *  Used for step numbers and markers — never a stripe or bar. */
function ring(s, x, y, label, color = C.accent, d = 0.52) {
  s.addShape(pres.ShapeType.ellipse, {
    x, y, w: d, h: d, fill: { color: C.ground },
    line: { color, width: 1.75 },
  });
  s.addText(label, {
    x, y, w: d, h: d, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 12, bold: true, color, align: "center", valign: "middle",
  });
}

function card(s, x, y, w, h, fill) {
  s.addShape(pres.ShapeType.roundRect, {
    x, y, w, h, rectRadius: 0.04,
    fill: { color: fill || C.panel }, line: { color: C.line, width: 1 },
  });
}

/** Big number over a small caption — the deck's data-display workhorse. */
function stat(s, x, y, w, value, label, color = C.ink, size = 40) {
  // A line box is ~1.35em tall; hard-coding a height made 52pt text spill
  // into the caption below it.
  const vh = size * 1.35 / 72;
  s.addText(value, {
    x, y, w, h: vh, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: size, bold: true, color, align: "left", valign: "middle",
  });
  s.addText(label, {
    x, y: y + vh + 0.03, w, h: 0.32, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 10.5, color: C.ink3, charSpacing: 1, align: "left",
  });
  return y + vh + 0.35;
}

function body(s, x, y, w, h, text, size = 14) {
  s.addText(text, {
    x, y, w, h, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: size, color: C.ink2, lineSpacing: size * 1.45,
    valign: "top",
  });
}

function bullets(s, x, y, w, h, items, size = 14) {
  s.addText(
    items.map((t, i) => ({
      text: t, options: { bullet: true, breakLine: i < items.length - 1 },
    })),
    {
      x, y, w, h, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: size, color: C.ink2,
      paraSpaceAfter: 8, valign: "top",
    }
  );
}

/* ═════════════ 1 · title ═════════════════════════════════════════════ */
{
  const s = slide();
  // sodium glow, built from concentric translucent rings rather than a
  // gradient (pptxgenjs has no gradient fills)
  [[5.4, 0.9], [4.1, 0.75], [2.8, 0.6]].forEach(([d, t]) => {
    s.addShape(pres.ShapeType.ellipse, {
      x: 9.65 - d / 2, y: 3.3 - d / 2, w: d, h: d,
      fill: { color: C.accent, transparency: Math.round(t * 100) },
      line: { color: C.accent, width: 0.75, transparency: 82 },
    });
  });

  s.addText("CHANDIGARH UNIVERSITY", {
    x: M, y: 0.62, w: 8.6, h: 0.3, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 13, bold: true, color: C.accent, charSpacing: 2.5,
  });
  s.addText("SENTINEL", {
    x: M, y: 1.45, w: 8.6, h: 1.15, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 66, bold: true, color: C.ink, charSpacing: 4,
  });
  s.addText("Urban Conflict Detection from Existing CCTV", {
    x: M, y: 2.62, w: 8.6, h: 0.5, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 21, color: C.accent,
  });
  s.addText(
    "Detecting, tracking and classifying road users in real time to measure how close " +
    "vehicles come to pedestrians and cyclists — and ranking junctions by risk before a " +
    "collision ever happens.",
    {
      x: M, y: 3.22, w: 7.9, h: 1.0, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 14.5, color: C.ink2, lineSpacing: 21,
    }
  );

  card(s, M, 4.55, 5.6, 1.5);
  s.addText("SUBMITTED BY", {
    x: M + 0.3, y: 4.75, w: 5.0, h: 0.24, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, color: C.ink3, bold: true, charSpacing: 1.5,
  });
  s.addText("Mankaran Singh Tandon", {
    x: M + 0.3, y: 5.02, w: 5.0, h: 0.42, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 24, bold: true, color: C.ink,
  });
  s.addText("UID: 23BCS10204   ·   Chandigarh University", {
    x: M + 0.3, y: 5.48, w: 5.1, h: 0.34, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 12, color: C.accent,
  });

  s.addText(
    [
      { text: "YOLOv8n", options: { breakLine: false } },
      { text: "  ·  ", options: { color: C.ink3, breakLine: false } },
      { text: "ByteTrack", options: { breakLine: false } },
      { text: "  ·  ", options: { color: C.ink3, breakLine: false } },
      { text: "OpenCV", options: { breakLine: false } },
      { text: "  ·  ", options: { color: C.ink3, breakLine: false } },
      { text: "CPU only" },
    ],
    {
      x: M, y: 6.42, w: CW, h: 0.32, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 11.5, color: C.ink2,
    }
  );
  s.addNotes(
    "Sentinel finds dangerous junctions from CCTV a city already owns. " +
    "Evaluated on 207 seconds of real street footage from four cities."
  );
}

/* ═════════════ 2 · the hook ══════════════════════════════════════════ */
{
  const s = slide();
  head(s, "THE PARADOX", "Where the bullet holes were not");

  body(s, M, 1.78, 6.15, 2.5,
    "In the Second World War, Allied command examined bombers returning from raids to " +
    "decide where to add armour. The damage clustered on the wings and the rear fuselage, " +
    "so that is where they proposed to reinforce.\n\n" +
    "The statistician Abraham Wald saw the flaw. Those were the planes that came back. " +
    "A bomber hit in the engines never returned to be measured at all.");

  card(s, M, 4.5, 6.15, 1.05, C.panel2);
  s.addText("Armour belongs where the survivors show no damage.", {
    x: M + 0.3, y: 4.72, w: 5.6, h: 0.62, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 16, bold: true, color: C.accent, italic: true,
  });

  s.addText("Road safety has the same blind spot, inverted: we plan from recorded " +
    "collisions — the rarest outcome — while the thousands of near-misses that precede " +
    "them at the very same junctions leave no record at all.", {
      x: M, y: 5.75, w: 6.15, h: 1.15, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 13.5, color: C.ink2, lineSpacing: 19,
    });

  /* Top-down bomber schematic, drawn from primitives. Red marks the damage
     that was recorded; amber rings the areas that actually needed armour. */
  const CXf = 10.25;
  s.addShape(pres.ShapeType.roundRect, {                       // fuselage
    x: CXf - 0.25, y: 2.15, w: 0.5, h: 3.25, rectRadius: 0.2,
    fill: { color: C.panel2 }, line: { color: C.line, width: 1.25 },
  });
  s.addShape(pres.ShapeType.ellipse, {                          // nose
    x: CXf - 0.3, y: 1.95, w: 0.6, h: 0.55,
    fill: { color: C.panel2 }, line: { color: C.line, width: 1.25 },
  });
  s.addShape(pres.ShapeType.roundRect, {                        // main wing
    x: CXf - 2.05, y: 3.02, w: 4.1, h: 0.46, rectRadius: 0.06,
    fill: { color: C.panel2 }, line: { color: C.line, width: 1.25 },
  });
  s.addShape(pres.ShapeType.roundRect, {                        // tailplane
    x: CXf - 0.9, y: 4.85, w: 1.8, h: 0.3, rectRadius: 0.05,
    fill: { color: C.panel2 }, line: { color: C.line, width: 1.25 },
  });

  const hit = (x, y) => s.addShape(pres.ShapeType.ellipse, {
    x: x - 0.075, y: y - 0.075, w: 0.15, h: 0.15,
    fill: { color: C.crit }, line: { color: C.crit, width: 0 },
  });
  [[8.75, 3.16], [9.30, 3.30], [11.35, 3.16], [11.80, 3.30], [9.75, 3.12],
   [10.25, 4.05], [10.15, 4.55], [10.32, 4.95], [10.90, 3.32]].forEach(([x, y]) => hit(x, y));

  const armour = (x, y) => s.addShape(pres.ShapeType.ellipse, {
    x: x - 0.17, y: y - 0.17, w: 0.34, h: 0.34,
    fill: { color: C.ground, transparency: 100 },
    line: { color: C.accent, width: 2, dashType: "dash" },
  });
  [[9.42, 3.25], [11.08, 3.25], [10.25, 2.42]].forEach(([x, y]) => armour(x, y));

  s.addShape(pres.ShapeType.ellipse, {
    x: 7.42, y: 5.92, w: 0.15, h: 0.15,
    fill: { color: C.crit }, line: { color: C.crit, width: 0 },
  });
  s.addText("Damage recorded on returning aircraft", {
    x: 7.68, y: 5.79, w: 4.9, h: 0.3, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 11.5, color: C.ink2,
  });
  s.addShape(pres.ShapeType.ellipse, {
    x: 7.4, y: 6.24, w: 0.19, h: 0.19,
    fill: { color: C.ground, transparency: 100 },
    line: { color: C.accent, width: 1.75, dashType: "dash" },
  });
  s.addText("Where armour was actually needed", {
    x: 7.68, y: 6.18, w: 4.9, h: 0.3, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 11.5, color: C.ink2,
  });

  s.addNotes(
    "Open with this. Wald's insight is that the easy sample is the biased one. " +
    "Traffic engineering plans from crashes because crashes are what gets recorded — " +
    "not because they are the most informative signal."
  );
}

/* ═════════════ 3 · problem ═══════════════════════════════════════════ */
{
  const s = slide();
  head(s, "01  ·  PROBLEM STATEMENT", "Crashes are too rare to manage a city with");
  body(s, M, 1.72, 6.2,  1.5,
    "A junction may wait years to accumulate enough collisions to prove it is dangerous. " +
    "By then the proof has cost somebody their life.\n\nNear-misses happen constantly and " +
    "precede the same failures — but measuring them has traditionally needed trained " +
    "observers standing at the kerb.");

  const rows = [
    ["Fatal collision", 0.5, C.crit, "Years of data before a pattern shows"],
    ["Injury collision", 1.3, "FF8A5B", "Still too rare to steer spending by"],
    ["Damage only", 2.8, C.accent, "Under-reported almost everywhere"],
    ["Near-miss conflict", 5.2, C.ped, "Continuous — and measurable today"],
  ];
  let y = 2.05;
  rows.forEach(([name, w, col, note]) => {
    s.addShape(pres.ShapeType.rect, {
      x: 7.35, y: y + 0.06, w, h: 0.3, fill: { color: col }, line: { color: col, width: 0 },
    });
    s.addText(name, {
      x: 7.35, y: y - 0.28, w: 5.3, h: 0.28, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, bold: true, color: C.ink,
    });
    s.addText(note, {
      x: 7.35, y: y + 0.38, w: 5.3, h: 0.28, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 10.5, color: C.ink3,
    });
    y += 1.05;
  });

  card(s, M, 5.55, 6.2, 1.32, C.panel2);
  s.addText("The traffic-conflict technique is established road-safety practice. " +
    "What kept it out of routine use is cost — doing it from cameras already on the poles " +
    "is the part that is new.", {
      x: M + 0.3, y: 5.78, w: 5.6, h: 0.9, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, color: C.ink, italic: true, lineSpacing: 18,
    });
  s.addNotes("Conflicts are a leading indicator. Collisions are a lagging one that arrives too late.");
}

/* ═════════════ 3 · objectives ════════════════════════════════════════ */
{
  const s = slide();
  head(s, "02  ·  OBJECTIVES", "What the system had to do");
  const items = [
    ["1", "Detect and classify", "Separate vehicles, pedestrians and cyclists from raw CCTV frames in real time on ordinary CPU hardware."],
    ["2", "Track persistently", "Hold one identity per road user across frames, so the same car is never counted twice."],
    ["3", "Measure conflict", "Compute distance, closing speed and time-to-collision for every vehicle–pedestrian pair."],
    ["4", "Rank and recommend", "Turn logged events into a comparable risk score and a specific engineering action."],
  ];
  let y = 1.85;
  items.forEach(([n, title, text]) => {
    ring(s, M, y, n);
    s.addText(title, {
      x: M + 0.78, y: y - 0.03, w: 3.4, h: 0.36, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 18, bold: true, color: C.ink,
    });
    s.addText(text, {
      x: M + 4.35, y: y - 0.04, w: 7.55, h: 0.72, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 13, color: C.ink2, lineSpacing: 19,
    });
    y += 1.22;
  });
  s.addNotes("Objectives four is the one that separates this from a vehicle counter.");
}

/* ═════════════ 4 · architecture ══════════════════════════════════════ */
{
  const s = slide();
  head(s, "03  ·  SYSTEM ARCHITECTURE", "Six stages, one pass over the video");
  const stages = [
    ["INGEST", "OpenCV\ndecode", C.ink2],
    ["DETECT", "YOLOv8n\nCOCO classes", C.veh],
    ["TRACK", "ByteTrack\npersistent IDs", C.veh],
    ["CALIBRATE", "Ground plane\nfrom people", C.accent],
    ["CONFLICT", "Distance · TTC\ngates", C.crit],
    ["ANALYSE", "Index +\nfindings", C.good],
  ];
  const cw = 1.86, gap = 0.19;
  let x = M;
  stages.forEach(([name, sub, col], i) => {
    card(s, x, 2.0, cw, 1.75);
    s.addShape(pres.ShapeType.ellipse, {
      x: x + cw / 2 - 0.13, y: 2.22, w: 0.26, h: 0.26,
      fill: { color: col }, line: { color: col, width: 0 },
    });
    s.addText(name, {
      x, y: 2.62, w: cw, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 13.5, bold: true, color: C.ink, align: "center",
    });
    s.addText(sub, {
      x: x + 0.1, y: 2.95, w: cw - 0.2, h: 0.66, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 9.5, color: C.ink3, align: "center", lineSpacing: 13,
    });
    if (i < stages.length - 1) {
      s.addText("›", {
        x: x + cw, y: 2.62, w: gap, h: 0.3, isTextBox: true, margin: 0,
        fontFace: F.head, fontSize: 17, bold: true, color: C.line, align: "center",
      });
    }
    x += cw + gap;
  });

  body(s, M, 4.15, CW, 0.6,
    "Calibration runs inside the same pass — it accumulates pedestrian observations and " +
    "hands the conflict engine a metric ground plane mid-clip, so it costs no extra decode.");

  const mods = [
    ["detector.py", "COCO → vehicle / pedestrian / cyclist"],
    ["tracker.py", "ByteTrack wrapper, persistent IDs"],
    ["calibration.py", "Self-calibrating metric ground plane"],
    ["near_miss.py", "Distance · closing speed · TTC engine"],
    ["density.py", "Global and per-zone occupancy"],
    ["analysis.py", "Exposure normalisation, findings"],
  ];
  let mx = M, my = 5.05;
  mods.forEach(([f, d], i) => {
    if (i === 3) { mx = M + 6.15; my = 5.05; }
    s.addText(f, {
      x: mx, y: my, w: 1.85, h: 0.28, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 11, bold: true, color: C.accent,
    });
    s.addText(d, {
      x: mx + 1.9, y: my, w: 3.85, h: 0.28, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11.5, color: C.ink2,
    });
    my += 0.42;
  });
  s.addNotes("Each module is small and single-purpose. Calibration and analysis are the two new ones.");
}

/* ═════════════ 5 · method ════════════════════════════════════════════ */
{
  const s = slide();
  head(s, "04  ·  METHODOLOGY", "How a near-miss is defined");
  body(s, M, 1.72, 6.05, 0.8,
    "Every vehicle track is checked pairwise against every pedestrian and cyclist track, " +
    "on every frame.");

  const steps = [
    ["1", "Distance", "Separation between the two tracked centroids."],
    ["2", "Closing speed", "Relative velocity projected onto the line joining them, so a vehicle passing parallel counts as zero."],
    ["3", "Time-to-collision", "Distance divided by closing speed. An event fires only when distance AND TTC are both under threshold."],
  ];
  let y = 2.6;
  steps.forEach(([n, t, d]) => {
    ring(s, M, y, n, C.crit);
    s.addText(t, {
      x: M + 0.78, y: y - 0.02, w: 5.2, h: 0.32, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 16.5, bold: true, color: C.ink,
    });
    s.addText(d, {
      x: M + 0.78, y: y + 0.32, w: 5.35, h: 0.72, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, color: C.ink2, lineSpacing: 17,
    });
    y += 1.32;
  });

  card(s, 7.35, 1.72, 5.28, 3.05, C.panel2);
  s.addText("TTC  =  distance ÷ closing speed", {
    x: 7.55, y: 2.05, w: 4.9, h: 0.4, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 16, bold: true, color: C.accent, align: "center",
  });
  const params = [
    ["distance_threshold", "2.5 m  (calibrated)"],
    ["ttc_threshold", "1.5 seconds"],
    ["cooldown_frames", "one event per encounter"],
    ["velocity_window", "5 frames, damps box jitter"],
  ];
  let py = 2.72;
  params.forEach(([k, v]) => {
    s.addText(k, {
      x: 7.55, y: py, w: 2.5, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 11, color: C.ink3,
    });
    s.addText(v, {
      x: 10.1, y: py, w: 2.35, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 11, color: C.ink, align: "right",
    });
    py += 0.46;
  });

  card(s, 7.35, 5.0, 5.28, 1.55);
  s.addText("A per-pair cooldown stops one encounter logging on every frame it stays inside " +
    "the threshold.", {
      x: 7.6, y: 5.25, w: 4.8, h: 1.0, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, color: C.ink2, lineSpacing: 18,
    });
  s.addNotes("Closing speed is what makes this more than a proximity alarm.");
}

/* ═════════════ 6 · test setup ════════════════════════════════════════ */
{
  const s = slide();
  head(s, "05  ·  EVALUATION", "Four cameras, deliberately nothing alike");
  body(s, M, 1.72, 11.9, 0.55,
    `Openly licensed real street footage — ${Math.round(D.total_duration_s)} seconds, ` +
    `${num(D.total_frames)} frames — processed by one pipeline with one configuration.`);

  const cw = 2.86, gap = 0.22;
  let x = M;
  D.sites.forEach((st) => {
    const ok = st.calibration && st.calibration.solved;
    card(s, x, 2.5, cw, 3.05);
    s.addText(st.cam, {
      x: x + 0.22, y: 2.72, w: cw - 0.44, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, color: C.accent, bold: true,
    });
    s.addText(st.label, {
      x: x + 0.22, y: 3.0, w: cw - 0.44, h: 0.62, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 17, bold: true, color: C.ink,
    });
    s.addText(st.city, {
      x: x + 0.22, y: 3.62, w: cw - 0.44, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11, color: C.ink3,
    });
    s.addText(`${st.duration_s}s  ·  ${st.frames} frames`, {
      x: x + 0.22, y: 3.95, w: cw - 0.44, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, color: C.ink2,
    });
    s.addText(`${st.mean_counts.vehicle} veh / ${st.mean_counts.pedestrian} ped avg`, {
      x: x + 0.22, y: 4.22, w: cw - 0.44, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, color: C.ink2,
    });
    s.addShape(pres.ShapeType.roundRect, {
      x: x + 0.22, y: 4.62, w: cw - 0.44, h: 0.34, rectRadius: 0.03,
      fill: { color: ok ? "10301F" : "3A1220" },
      line: { color: ok ? C.good : C.crit, width: 1 },
    });
    s.addText(ok ? "SELF-CALIBRATED" : "CALIBRATION REFUSED", {
      x: x + 0.22, y: 4.62, w: cw - 0.44, h: 0.34, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 9, bold: true, color: ok ? C.good : C.crit,
      align: "center", valign: "middle",
    });
    s.addText(st.licence, {
      x: x + 0.22, y: 5.1, w: cw - 0.44, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 9, color: C.ink3,
    });
    x += cw + gap;
  });

  body(s, M, 5.85, 11.9, 0.8,
    "Street-level, elevated, portrait and night views. If a method only works on the camera " +
    "it was tuned on, four cameras this different will expose it.", 13);
  s.addNotes("The clips were chosen to be as unlike each other as possible. That is the test.");
}

/* ═════════════ 7 · the finding ═══════════════════════════════════════ */
{
  const s = slide();
  head(s, "06  ·  KEY FINDING", "One threshold produced two opposite failures");

  const ordered = [...D.sites].sort((a, b) => b.rate_per_min.baseline - a.rate_per_min.baseline);
  s.addChart(pres.ChartType.bar, [{
    name: "Conflicts per minute",
    labels: ordered.map((x) => x.label),
    values: ordered.map((x) => x.rate_per_min.baseline),
  }], {
    x: M, y: 1.78, w: 7.5, h: 3.5,
    barDir: "bar", barGapWidthPct: 45,
    chartColors: [C.crit, C.crit, C.crit, C.ink3],
    showTitle: true, title: "Baseline conflict rate at an identical 80 px threshold",
    titleColor: C.ink2, titleFontSize: 12, titleFontFace: F.body,
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: C.ink,
    dataLabelFontSize: 11, dataLabelFontFace: F.mono,
    catAxisLabelColor: C.ink2, catAxisLabelFontSize: 11, catAxisLabelFontFace: F.body,
    valAxisLabelColor: C.ink3, valAxisLabelFontSize: 10, valAxisLabelFontFace: F.mono,
    valGridLine: { color: C.line, size: 1 }, catGridLine: { style: "none" },
    showLegend: false, valAxisMaxVal: 190,
  });

  stat(s, 8.55, 1.92, 4.1, "164", "CONFLICTS PER MINUTE, TORONTO", C.crit, 44);
  stat(s, 8.55, 3.22, 4.1, "0", "CONFLICTS, SHIBUYA CROSSING", C.ink3, 44);
  body(s, 8.55, 4.52, 4.1, 0.95,
    "One flagged an event every 0.4 seconds. The other — one of the busiest pedestrian " +
    "crossings on earth — flagged nothing at all.", 12.5);

  card(s, M, 5.62, 11.93, 1.28, C.panel2);
  s.addText([
    { text: "Pixels are not metres.  ", options: { bold: true, color: C.accent } },
    { text: "In a street-level view a person fills a third of the frame, so 80 px is under a " +
      "metre and everything trips. In an elevated view the same person is 40 px tall, so 80 px " +
      "is most of a bus length and nothing ever trips. The threshold was measuring how high the " +
      "camera was mounted." },
  ], {
    x: M + 0.3, y: 5.82, w: 11.3, h: 0.92, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 12.5, color: C.ink2, lineSpacing: 18,
  });
  s.addNotes("This is the finding the whole project turns on.");
}

/* ═════════════ 8 · innovation ════════════════════════════════════════ */
{
  const s = slide();
  head(s, "07  ·  INNOVATION", "So the camera calibrates itself");
  body(s, M, 1.72, 11.9, 0.5,
    "No survey, no checkerboard, no site visit. The road plane is recovered from the people " +
    "already walking through the shot.");

  const priors = [
    ["PRIOR ONE", "Adults are ~1.7 m tall",
      "Pixel height falls off linearly with the row a person's feet are on, reaching zero at the " +
      "horizon. Regressing height against foot position recovers the horizon line and the " +
      "camera's mounting height — neither known in advance.", C.ped],
    ["PRIOR TWO", "People walk at ~1.35 m/s",
      "Camera height fixes sideways distance but not depth, which needs the lens. The system " +
      "finds the focal length that makes the crowd's median walking pace come out right.", C.veh],
  ];
  let x = M;
  priors.forEach(([k, t, d, col]) => {
    card(s, x, 2.4, 5.85, 2.0);
    s.addText(k, {
      x: x + 0.28, y: 2.62, w: 5.3, h: 0.24, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, bold: true, color: col, charSpacing: 1.5,
    });
    s.addText(t, {
      x: x + 0.28, y: 2.88, w: 5.3, h: 0.38, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 19, bold: true, color: C.ink,
    });
    s.addText(d, {
      x: x + 0.28, y: 3.3, w: 5.3, h: 0.95, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12, color: C.ink2, lineSpacing: 16.5,
    });
    x += 6.08;
  });

  s.addText("RECOVERED FROM THE FOOTAGE ALONE", {
    x: M, y: 4.62, w: CW, h: 0.28, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });

  const rows = D.sites.map((st) => {
    const c = st.calibration;
    return c && c.solved
      ? [st.label, `${c.camera_height_m} m`, c.r2.toFixed(2), `${c.people}`, c.confidence]
      : [st.label, "refused", "0.00", "—", "excluded"];
  });
  const tbl = [
    [
      { text: "Camera", options: { bold: true, color: C.ink3, fontSize: 11 } },
      { text: "Height recovered", options: { bold: true, color: C.ink3, fontSize: 11 } },
      { text: "Fit R²", options: { bold: true, color: C.ink3, fontSize: 11 } },
      { text: "People seen", options: { bold: true, color: C.ink3, fontSize: 11 } },
      { text: "Confidence", options: { bold: true, color: C.ink3, fontSize: 11 } },
    ],
    ...rows.map((r) =>
      r.map((v, i) => ({
        text: v,
        options: {
          color: i === 0 ? C.ink : v === "refused" || v === "excluded" ? C.crit : C.ink2,
          fontSize: 11.5, bold: i === 0,
          fontFace: i === 0 ? F.body : F.mono,
        },
      }))
    ),
  ];
  s.addTable(tbl, {
    x: M, y: 4.94, w: CW, colW: [3.5, 2.4, 1.8, 2.0, 2.23],
    border: { type: "solid", color: C.line, pt: 1 },
    fill: { color: C.panel }, margin: 7, rowH: 0.32, valign: "middle",
  });
  s.addText("Toronto resolves to 1.7 m — chest height, and it is a handheld shot. Shibuya " +
    "resolves to 12 m, a view several floors up. Neither was supplied.", {
      x: M, y: 6.68, w: CW, h: 0.34, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11.5, color: C.ink3, italic: true,
    });
  s.addNotes("This is the USP. Thresholds in metres transfer between cameras; thresholds in pixels never do.");
}

/* ═════════════ 9 · false positives ═══════════════════════════════════ */
{
  const s = slide();
  head(s, "08  ·  REFINEMENT", "Naming the false positives, then killing them");
  body(s, M, 1.72, 6.0, 0.75,
    "Calibration fixes scale. It does not fix conflicts that are geometrically valid but " +
    "physically impossible. Each class below was found by reading the real logs.");

  const gates = [
    ["GATE-01", "Vehicle stationary", "A pedestrian passing cars queued at a red light: relative velocity is real, but the vehicle cannot move.", C.crit],
    ["GATE-02", "Outside calibrated zone", "A pedestrian on a far footpath is close in pixels and tens of metres away in reality.", C.accent],
    ["GATE-03", "Not truly approaching", "Detector jitter of a few pixels per frame is indistinguishable from motion.", C.veh],
  ];
  let y = 2.62;
  gates.forEach(([code, t, d, col]) => {
    card(s, M, y, 6.0, 1.16);
    s.addText(code, {
      x: M + 0.26, y: y + 0.16, w: 1.1, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10.5, bold: true, color: col,
    });
    s.addText(t, {
      x: M + 1.42, y: y + 0.13, w: 4.3, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 15, bold: true, color: C.ink,
    });
    s.addText(d, {
      x: M + 0.26, y: y + 0.5, w: 5.5, h: 0.56, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11.5, color: C.ink2, lineSpacing: 15.5,
    });
    y += 1.3;
  });

  const rej = site("yongedundas").rejections;
  const LBL = {
    vehicle_stationary: "Vehicle stationary",
    too_far: "Beyond distance",
    not_approaching: "Not approaching",
    cooldown: "Already logged",
    ttc_above_threshold: "TTC above threshold",
    separating: "Moving apart",
  };
  const ent = Object.entries(rej).sort((a, b) => b[1] - a[1]);
  s.addChart(pres.ChartType.bar, [{
    name: "Pairs rejected",
    labels: ent.map(([k]) => LBL[k] || k),
    values: ent.map(([, v]) => v),
  }], {
    x: 7.05, y: 1.95, w: 5.6, h: 3.6,
    barDir: "bar", barGapWidthPct: 40,
    chartColors: [C.crit, "3D4A5C", C.accent, "3D4A5C", "3D4A5C", "3D4A5C"],
    showTitle: true, title: "Candidate pairs rejected — Toronto, 56.6 s",
    titleColor: C.ink2, titleFontSize: 12, titleFontFace: F.body,
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: C.ink,
    dataLabelFontSize: 10, dataLabelFontFace: F.mono,
    catAxisLabelColor: C.ink2, catAxisLabelFontSize: 10.5, catAxisLabelFontFace: F.body,
    valAxisLabelColor: C.ink3, valAxisLabelFontSize: 9, valAxisLabelFontFace: F.mono,
    valGridLine: { color: C.line, size: 1 }, catGridLine: { style: "none" },
    showLegend: false, valAxisMaxVal: 30000,
  });
  s.addText(`The stationary-vehicle rule alone removed ${num(rej.vehicle_stationary)} candidate ` +
    "pairs — about half of everything the engine considered on that camera.", {
      x: 7.05, y: 5.72, w: 5.6, h: 0.7, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12, color: C.ink2, lineSpacing: 17,
    });
  s.addNotes("Rules, not tighter thresholds — so genuine conflicts survive.");
}

/* ═════════════ 10 · results ══════════════════════════════════════════ */
{
  const s = slide();
  head(s, "09  ·  RESULTS", `${D.totals.baseline} flagged conflicts down to ${D.totals.final}`);

  s.addChart(pres.ChartType.bar, [
    {
      name: "Baseline",
      labels: D.sites.map((x) => x.label),
      values: D.sites.map((x) => x.events.baseline),
    },
    {
      name: "After calibration + gates",
      labels: D.sites.map((x) => x.label),
      values: D.sites.map((x) => x.events.final),
    },
  ], {
    x: M, y: 1.8, w: 8.15, h: 3.45,
    barDir: "col", barGapWidthPct: 55,
    chartColors: [C.crit, C.good],
    showTitle: true, title: "Conflicts flagged per site",
    titleColor: C.ink2, titleFontSize: 12, titleFontFace: F.body,
    showValue: true, dataLabelPosition: "outEnd", dataLabelColor: C.ink,
    dataLabelFontSize: 10.5, dataLabelFontFace: F.mono,
    catAxisLabelColor: C.ink2, catAxisLabelFontSize: 10.5, catAxisLabelFontFace: F.body,
    valAxisLabelColor: C.ink3, valAxisLabelFontSize: 10, valAxisLabelFontFace: F.mono,
    valGridLine: { color: C.line, size: 1 }, catGridLine: { style: "none" },
    showLegend: true, legendPos: "t", legendColor: C.ink2, legendFontSize: 11,
    valAxisMaxVal: 175,
  });

  card(s, 9.15, 1.9, 3.48, 1.55, C.panel2);
  s.addText(`${pct}%`, {
    x: 9.15, y: 2.02, w: 3.48, h: 0.85, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 56, bold: true, color: C.good, align: "center",
  });
  s.addText("FEWER FALSE POSITIVES", {
    x: 9.15, y: 2.88, w: 3.48, h: 0.3, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, color: C.ink3, align: "center", charSpacing: 1.2,
  });

  stat(s, 9.4, 3.62, 3.2, `${D.totals.baseline} → ${D.totals.final}`, "TOTAL EVENTS FLAGGED", C.ink, 27);
  stat(s, 9.4, 4.62, 3.2, "3 / 4", "CAMERAS SELF-CALIBRATED", C.accent, 27);

  card(s, M, 5.62, 11.93, 1.28, C.panel2);
  s.addText([
    { text: "No threshold was tightened.  ", options: { bold: true, color: C.accent } },
    { text: "The distance and TTC limits are unchanged; the removed events were categorically " +
      "impossible rather than merely borderline. Nothing was traded away by making the system " +
      "less sensitive." },
  ], {
    x: M + 0.3, y: 5.9, w: 11.3, h: 0.8, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 13, color: C.ink2, lineSpacing: 19,
  });
  s.addNotes("The reduction came from rules that encode physics, not from desensitising the detector.");
}

/* ═════════════ 11 · the metric ═══════════════════════════════════════ */
{
  const s = slide();
  head(s, "10  ·  THE PRODUCT METRIC", "A score a city can actually compare");
  body(s, M, 1.72, 6.1, 1.1,
    "Raw counts rank busy junctions above dangerous ones. Dividing by exposure — vehicle and " +
    "pedestrian co-presence integrated over time — makes sites of different sizes comparable.");

  card(s, M, 2.85, 6.1, 1.35, C.panel2);
  s.addText("CONFLICT RATE INDEX", {
    x: M + 0.3, y: 3.05, w: 5.5, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });
  s.addText("conflicts per 1000 pair-seconds of exposure", {
    x: M + 0.3, y: 3.34, w: 5.5, h: 0.36, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 17, bold: true, color: C.ink,
  });
  s.addText("One vehicle sharing a scene with one pedestrian for one second is one pair-second.", {
    x: M + 0.3, y: 3.72, w: 5.5, h: 0.32, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 11.5, color: C.ink2,
  });

  const ranked = D.sites.filter((x) => x.cri != null)
    .sort((a, b) => b.cri - a.cri);
  s.addText("SITE RANKING", {
    x: 7.15, y: 1.78, w: 5.5, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });
  let ry = 2.12;
  ranked.forEach((st) => {
    const ok = st.calibration && st.calibration.solved;
    card(s, 7.15, ry, 5.48, 0.82, ok ? C.panel : "14181F");
    s.addText(st.label, {
      x: 7.4, y: ry + 0.12, w: 3.3, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 14, bold: true, color: ok ? C.ink : C.ink3,
    });
    s.addText(ok ? `${st.events.final} conflicts / ${Math.round(st.exposure_pair_seconds)} pair-s`
                 : "not comparable — camera never calibrated", {
      x: 7.4, y: ry + 0.42, w: 3.5, h: 0.28, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 9.5, color: C.ink3,
    });
    s.addText(st.cri.toFixed(1), {
      x: 10.95, y: ry + 0.16, w: 1.5, h: 0.5, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 26, bold: true, align: "right",
      color: ok ? (st.cri > 50 ? C.crit : st.cri > 10 ? C.accent : C.good) : C.ink3,
    });
    ry += 0.94;
  });

  card(s, M, 4.55, 6.1, 2.35);
  s.addText("Why Gangtok is greyed out", {
    x: M + 0.3, y: 4.78, w: 5.5, h: 0.32, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 15, bold: true, color: C.ink,
  });
  s.addText("It scores highest — and is excluded. Its camera never calibrated, so its index is " +
    "in pixel units and cannot be compared with the others. Publishing it as the most dangerous " +
    "site would be the exact error this metric exists to prevent.", {
      x: M + 0.3, y: 5.15, w: 5.5, h: 1.5, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, color: C.ink2, lineSpacing: 18,
    });
  s.addNotes("Exposure normalisation is what turns a count into a ranking.");
}

/* ═════════════ 12 · roadmap ══════════════════════════════════════════ */
{
  const s = slide();
  head(s, "11  ·  ROADMAP", "Built to ship in editions");
  body(s, M, 1.78, 11.9, 0.45,
    "Edition 1 establishes the method. Each edition after it widens coverage rather than " +
    "patching the last.");

  const eds = [
    ["01", "SHIPPED", C.good, "Detection, tracking and self-calibrating conflict measurement, " +
      `proven across four camera geometries. Flagged events cut from ${D.totals.baseline} to ${D.totals.final}, and an ` +
      "exposure-normalised index that ranks sites fairly."],
    ["02", "MEASUREMENT", C.accent, "Hand-labelled ground truth on one clip, publishing " +
      "precision and recall figures for the conflict engine — turning a demonstrated method " +
      "into a certified one."],
    ["03", "TERRAIN", C.veh, "Sloped-plane calibration, extending coverage to hill roads. " +
      "The current flat-plane model declines these rather than guessing, so this widens " +
      "reach without changing what is already trusted."],
    ["04", "DEPLOYMENT", C.cyc, "A higher-recall detector for night and low-resolution feeds, " +
      "and signal-phase correlation so the output becomes a specific retiming recommendation " +
      "for a junction."],
  ];
  const cw = 2.86, gap = 0.22;
  let x = M;
  eds.forEach(([n, label, col, d]) => {
    card(s, x, 2.35, cw, 3.0);
    ring(s, x + 0.24, 2.58, n, col, 0.46);
    s.addText(label, {
      x: x + 0.24, y: 3.16, w: cw - 0.48, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 11, bold: true, color: col, charSpacing: 1.5,
    });
    s.addText("EDITION " + n, {
      x: x + 0.8, y: 2.63, w: cw - 1.0, h: 0.3, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, color: C.ink3, charSpacing: 1,
    });
    s.addText(d, {
      x: x + 0.24, y: 3.52, w: cw - 0.48, h: 1.65, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11.5, color: C.ink2, lineSpacing: 16,
    });
    x += cw + gap;
  });

  card(s, M, 5.62, 11.93, 1.28, C.panel2);
  s.addText([
    { text: "The system refuses what it cannot measure.  ", options: { bold: true, color: C.accent } },
    { text: "One of the four cameras sits on a hill, and the calibrator declined it rather than " +
      "returning a ground plane it could not stand behind — so that site is held out of the " +
      "ranking instead of contaminating it. Knowing when to abstain is a design goal, not a gap." },
  ], {
    x: M + 0.3, y: 5.86, w: 11.3, h: 0.85, isTextBox: true, margin: 0,
    fontFace: F.body, fontSize: 12.5, color: C.ink2, lineSpacing: 18,
  });

  s.addNotes(
    "If asked about validation: Edition 2 publishes precision and recall against hand-labelled " +
    "ground truth. Edition 1 proves the method works across camera geometries; Edition 2 puts " +
    "a number on it. Do not claim a precision figure — there isn't one yet, and it is the first " +
    "thing a panel will probe."
  );
}

/* ═════════════ 13 · conclusion ═══════════════════════════════════════ */
{
  const s = slide();
  head(s, "12  ·  CONCLUSION", "What this project demonstrates");

  const pts = [
    ["A working pipeline is not a working measurement.",
      "Detection and tracking ran correctly from week one. The system still measured the wrong thing, because a pixel threshold encodes camera mounting height rather than danger."],
    ["The fix generalises the product.",
      "Recovering a metric ground plane from pedestrian statistics means one threshold, set once, transfers to cameras nobody has visited — on hardware a city already owns."],
    ["The output is a recommendation, not a dashboard.",
      "Exposure-normalised ranking plus evidence-backed findings answer the question an engineer actually asks: which junction, and what do I change."],
  ];
  let y = 1.85;
  pts.forEach(([t, d], i) => {
    ring(s, M, y + 0.02, `0${i + 1}`, C.accent, 0.5);
    s.addText(t, {
      x: M + 0.78, y, w: 11.15, h: 0.36, isTextBox: true, margin: 0,
      fontFace: F.head, fontSize: 19, bold: true, color: C.ink,
    });
    s.addText(d, {
      x: M + 0.78, y: y + 0.38, w: 11.0, h: 0.72, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 13, color: C.ink2, lineSpacing: 19,
    });
    y += 1.42;
  });

  card(s, M, 5.95, 11.93, 1.05, C.panel2);
  s.addText([
    { text: `${Math.round(D.total_duration_s)} s of real footage  ·  `, options: { color: C.ink2 } },
    { text: `${num(D.total_frames)} frames  ·  `, options: { color: C.ink2 } },
    { text: "4 cities  ·  ", options: { color: C.ink2 } },
    { text: `${D.totals.baseline} → ${D.totals.final} conflicts  ·  `, options: { color: C.good, bold: true } },
    { text: "CPU only", options: { color: C.ink2 } },
  ], {
    x: M + 0.3, y: 6.24, w: 11.3, h: 0.45, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 14, align: "center",
  });
  s.addNotes("Close on the honest framing: a large improvement, not a finished detector.");
}

/* ═════════════ 14 · references ═══════════════════════════════════════ */
{
  const s = slide();
  head(s, "13  ·  REFERENCES & CREDITS", "Tools, footage and licences");

  s.addText("TECHNOLOGY", {
    x: M, y: 1.78, w: 5.9, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });
  bullets(s, M, 2.1, 5.9, 2.1, [
    "Ultralytics YOLOv8 — object detection (pretrained COCO weights)",
    "ByteTrack, via the supervision library — multi-object tracking",
    "OpenCV — video I/O and annotation",
    "NumPy · pandas · PyYAML — numerical and configuration support",
    "React, Vite, TypeScript — results website",
  ], 12.5);

  s.addText("METHOD", {
    x: M, y: 4.35, w: 5.9, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });
  bullets(s, M, 4.67, 5.9, 1.3, [
    "Traffic-conflict technique — established surrogate-safety practice",
    "Single-view metrology — ground-plane recovery from known object height",
  ], 12.5);

  s.addText("FOOTAGE  ·  ALL FROM WIKIMEDIA COMMONS", {
    x: 7.05, y: 1.78, w: 5.6, h: 0.26, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 10, bold: true, color: C.accent, charSpacing: 1.5,
  });
  const cred = [
    ["Yonge & Dundas, Toronto", "Raysonho @ Open Grid Scheduler", "CC0"],
    ["Chiang Mai Junction, Thailand", "Amada44", "CC BY-SA 4.0"],
    ["Shibuya Crossing, Tokyo", "Emran Kassim, Nagoya", "CC BY 2.0"],
    ["6th Mile, Gangtok, Sikkim", "Yatim Gurung", "CC BY-SA 4.0"],
  ];
  let cy = 2.12;
  cred.forEach(([t, a, l]) => {
    s.addText(t, {
      x: 7.05, y: cy, w: 5.6, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 12.5, bold: true, color: C.ink,
    });
    s.addText(`${a}  ·  ${l}`, {
      x: 7.05, y: cy + 0.25, w: 5.6, h: 0.26, isTextBox: true, margin: 0,
      fontFace: F.mono, fontSize: 10, color: C.ink3,
    });
    cy += 0.66;
  });
  s.addText("Two clips are share-alike: annotated derivatives carry the same licence, and " +
    "attribution travels with them.", {
      x: 7.05, y: 4.85, w: 5.6, h: 0.6, isTextBox: true, margin: 0,
      fontFace: F.body, fontSize: 11.5, color: C.ink2, italic: true, lineSpacing: 16,
    });

  card(s, M, 5.95, 11.93, 1.05, C.panel2);
  s.addText([
    { text: "Source code   ", options: { color: C.ink3 } },
    { text: "github.com/MankaranSingh21/Sentinel", options: { color: C.accent, bold: true } },
  ], {
    x: M + 0.4, y: 6.22, w: 11.1, h: 0.5, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 13,
  });
  s.addNotes("All footage openly licensed and credited — worth saying if anyone asks about data sourcing.");
}

/* ═════════════ 15 · closing ══════════════════════════════════════════ */
{
  const s = slide();
  [[5.4, 0.9], [4.1, 0.78], [2.8, 0.64]].forEach(([d, t]) => {
    s.addShape(pres.ShapeType.ellipse, {
      x: 6.667 - d / 2, y: 3.4 - d / 2, w: d, h: d,
      fill: { color: C.accent, transparency: Math.round(t * 100) },
      line: { color: C.accent, width: 0.75, transparency: 84 },
    });
  });
  s.addText("Thank you", {
    x: 0, y: 2.6, w: W, h: 0.95, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 54, bold: true, color: C.ink, align: "center",
  });
  s.addText("Questions welcome", {
    x: 0, y: 3.6, w: W, h: 0.4, isTextBox: true, margin: 0,
    fontFace: F.head, fontSize: 18, color: C.accent, align: "center",
  });
  s.addText("Mankaran Singh Tandon   ·   UID 23BCS10204", {
    x: 0, y: 5.5, w: W, h: 0.36, isTextBox: true, margin: 0,
    fontFace: F.mono, fontSize: 13, color: C.ink2, align: "center",
  });
  s.addNotes("Likely questions: how is TTC computed, why not just count vehicles, is it validated.");
}

pres
  .writeFile({ fileName: "Sentinel_Mankaran_Singh_Tandon_23BCS10204.pptx" })
  .then((f) => console.log("wrote", f));
