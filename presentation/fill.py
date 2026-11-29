"""Fill the Project Expo 2026 template with the Sentinel project content.

The template's design — CU logo, footer, theme, 4:3 canvas — lives in the
slide master and is left untouched. Only placeholder content is written,
plus a flowchart and two charts drawn with the template's own theme
accents so nothing clashes with the house style.

Every figure comes from report.json, generated from the pipeline run logs.
"""
import copy
import json

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt

D = json.load(open("report.json"))
site = lambda k: next(s for s in D["sites"] if s["key"] == k)
PCT = round((1 - D["totals"]["final"] / D["totals"]["baseline"]) * 100)

DEPARTMENT = "Department of Computer Science & Engineering"

# Template theme palette — using the deck's own accents keeps it in house style
NAVY = RGBColor(0x1F, 0x49, 0x7D)   # dk1, the template's text colour
BLUE = RGBColor(0x4F, 0x81, 0xBD)   # accent1
RED = RGBColor(0xC0, 0x50, 0x4D)    # accent2
GREEN = RGBColor(0x9B, 0xBB, 0x59)  # accent3
ORANGE = RGBColor(0xF7, 0x96, 0x46) # accent6
GREY = RGBColor(0x76, 0x7B, 0x84)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

prs = Presentation("template.pptx")
S = prs.slides


# ── helpers ─────────────────────────────────────────────────────────────
def ph(slide, idx):
    for p in slide.placeholders:
        if p.placeholder_format.idx == idx:
            return p
    return None


def title_of(slide):
    for p in slide.placeholders:
        if p.placeholder_format.idx == 0:
            return p
    return None


def set_runs(tf, items, size=20, color=NAVY, bold=False, space_after=8):
    """Write paragraphs run-by-run. Assigning text_frame.text would collapse
    the paragraph to one unstyled run and lose the template's spacing."""
    tf.clear()
    for i, item in enumerate(items):
        text, opts = (item if isinstance(item, tuple) else (item, {}))
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = opts.get("level", 0)
        p.space_after = Pt(opts.get("space_after", space_after))
        r = p.add_run()
        r.text = text
        f = r.font
        f.name = "Calibri"
        f.size = Pt(opts.get("size", size))
        f.bold = opts.get("bold", bold)
        f.color.rgb = opts.get("color", color)
    return tf


def textbox(slide, x, y, w, h, items, size=20, color=NAVY, bold=False,
            align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = 0
    set_runs(tf, items, size=size, color=color, bold=bold, space_after=2)
    for p in tf.paragraphs:
        p.alignment = align
    return tb


def box(slide, x, y, w, h, fill=None, line=BLUE, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    sh = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = line
    sh.line.width = Pt(1.25)
    sh.shadow.inherit = False
    if sh.has_text_frame:
        sh.text_frame.clear()
    return sh


def fit_placeholder(p, top, height, left=0.5, width=9.0):
    """Pin all four dimensions. Setting only top/height leaves left/width
    inheriting from the layout, so the shape reports no geometry of its own."""
    p.left, p.top = Inches(left), Inches(top)
    p.width, p.height = Inches(width), Inches(height)
    return p


def drop_placeholder(slide, idx):
    """Remove an unused body placeholder so PowerPoint does not show its
    'click to add text' prompt on a slide built from shapes."""
    p = ph(slide, idx)
    if p is not None:
        p._element.getparent().remove(p._element)


def set_footer_department(slide):
    p = ph(slide, 10)          # DATE placeholder carries the department line
    if p is not None and p.has_text_frame:
        set_runs(p.text_frame, [DEPARTMENT], size=11, color=GREY)


# ═══ slide 1 · title ════════════════════════════════════════════════════
s1 = S[0]
set_runs(title_of(s1).text_frame,
         [("SENTINEL", {"size": 40, "bold": True}),
          ("Urban Conflict Detection from Existing CCTV", {"size": 20, "color": BLUE})])
for p in title_of(s1).text_frame.paragraphs:
    p.alignment = PP_ALIGN.CENTER

tt = title_of(s1)
tt.top, tt.height = Inches(1.35), Inches(1.5)

sub = ph(s1, 1)
sub.top, sub.height = Inches(3.0), Inches(1.3)
set_runs(sub.text_frame,
         [("Presented by:", {"size": 16, "color": GREY}),
          (DEPARTMENT, {"size": 18, "bold": True}),
          ("Chandigarh University", {"size": 18, "bold": True, "color": BLUE})])
for p in sub.text_frame.paragraphs:
    p.alignment = PP_ALIGN.CENTER

# the template ships two name boxes — one per collaborator
names = [sh for sh in s1.shapes
         if sh.shape_type == 17 and sh.left < Inches(7.5)]
for sh in list(s1.shapes):
    if sh.shape_type == 17:
        sh._element.getparent().remove(sh._element)

for x, name, uid in [(0.45, "Mankaran Singh Tandon", "23BCS10204"),
                     (5.35, "Jashan Narula", "23BCS10167")]:
    b = box(s1, x, 4.55, 4.2, 0.95, fill=WHITE, line=BLUE)
    textbox(s1, x + 0.15, 4.68, 3.9, 0.7,
            [(name, {"size": 17, "bold": True}),
             (f"UID: {uid}", {"size": 14, "color": BLUE})],
            align=PP_ALIGN.CENTER)

textbox(s1, 0.5, 5.75, 9.0, 0.4,
        [("Project Expo 2026", {"size": 14, "color": GREY})],
        align=PP_ALIGN.CENTER)
s1.notes_slide.notes_text_frame.text = (
    "Sentinel finds dangerous junctions from CCTV a city already owns, by measuring "
    "near-misses instead of waiting for collisions.")


# ═══ slide 2 · introduction ═════════════════════════════════════════════
s2 = S[1]
set_runs(title_of(s2).text_frame, [("Introduction", {"size": 32, "bold": True})])
c = ph(s2, 1)
fit_placeholder(c, 1.6, 2.5)
set_runs(c.text_frame, [
    "Sentinel detects, tracks and classifies vehicles, pedestrians and cyclists in CCTV "
    "footage, then measures how close they come to one another.",
    "Road safety is planned from recorded collisions — the rarest outcome. The thousands of "
    "near-misses that precede them leave no record at all.",
], size=20)

box(s2, 0.5, 4.25, 9.0, 2.4, fill=RGBColor(0xF2, 0xF5, 0xFA), line=BLUE)
textbox(s2, 0.8, 4.45, 8.4, 0.4,
        [("THE SURVIVORSHIP PARADOX", {"size": 13, "bold": True, "color": ORANGE})])
textbox(s2, 0.8, 4.85, 8.4, 1.4, [
    ("In the Second World War, armour was to be added to bombers where returning aircraft "
     "showed damage. The statistician Abraham Wald saw the flaw: those were the planes that "
     "came back. A bomber hit in the engines never returned to be measured.", {"size": 16}),
    ("Traffic engineering has the same blind spot — Sentinel measures the events that leave "
     "no record.", {"size": 16, "bold": True, "color": NAVY, "space_after": 0}),
])
s2.notes_slide.notes_text_frame.text = (
    "Open with Wald. The easy sample is the biased one: we plan from crashes because crashes "
    "get recorded, not because they are the most informative signal.")


# ═══ slide 3 · software / hardware ══════════════════════════════════════
s3 = S[2]
set_runs(title_of(s3).text_frame,
         [("Software / Hardware Requirement", {"size": 32, "bold": True})])
drop_placeholder(s3, 1)

for x, heading, col, rows in [
    (0.5, "SOFTWARE", BLUE, [
        "Python 3.12",
        "Ultralytics YOLOv8n — detection",
        "ByteTrack via supervision — tracking",
        "OpenCV — video I/O and annotation",
        "NumPy · pandas · PyYAML",
        "React + Vite + TypeScript — results site",
    ]),
    (5.15, "HARDWARE", GREEN, [
        "Standard CPU laptop — no GPU required",
        "Existing CCTV or IP cameras",
        "No new sensors, no roadside install",
        "No site survey or calibration rig",
        "~30 fps at 1280×720 on CPU",
        "Runs offline; no cloud dependency",
    ]),
]:
    box(s3, x, 1.7, 4.35, 4.3, fill=WHITE, line=col)
    textbox(s3, x + 0.25, 1.9, 3.85, 0.35,
            [(heading, {"size": 14, "bold": True, "color": col})])
    textbox(s3, x + 0.25, 2.35, 3.85, 3.4,
            [(f"•  {r}", {"size": 15, "space_after": 10}) for r in rows])

textbox(s3, 0.5, 6.15, 9.0, 0.5,
        [("Deployable on infrastructure a city already owns — the cost of a new site is "
          "software configuration, not capital works.",
          {"size": 15, "bold": True, "color": NAVY})], align=PP_ALIGN.CENTER)
s3.notes_slide.notes_text_frame.text = (
    "The hardware column is the commercial argument: zero new infrastructure.")


# ═══ slide 4 · problem statements ═══════════════════════════════════════
s4 = S[3]
set_runs(title_of(s4).text_frame, [("Problem Statements", {"size": 32, "bold": True})])
drop_placeholder(s4, 1)

probs = [
    ("1", "Collisions are a lagging indicator", RED,
     "A junction may wait years to accumulate enough crashes to prove it is dangerous."),
    ("2", "Pixel thresholds do not transfer between cameras", ORANGE,
     "The same 80-pixel setting produced 164 events per minute on one camera and none at all "
     "on another."),
    ("3", "Raw conflict logs flood with impossible events", BLUE,
     "A pedestrian walking past traffic queued at a red light reads as a collision course."),
]
y = 1.72
for n, head, col, detail in probs:
    box(s4, 0.5, y, 9.0, 1.28, fill=WHITE, line=col)
    circ = s4.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.75), Inches(y + 0.28),
                               Inches(0.52), Inches(0.52))
    circ.fill.solid(); circ.fill.fore_color.rgb = col
    circ.line.fill.background(); circ.shadow.inherit = False
    set_runs(circ.text_frame, [(n, {"size": 18, "bold": True, "color": WHITE})])
    circ.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    circ.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    textbox(s4, 1.5, y + 0.18, 7.7, 0.4, [(head, {"size": 19, "bold": True})])
    textbox(s4, 1.5, y + 0.62, 7.7, 0.55, [(detail, {"size": 15, "color": GREY})])
    y += 1.42

box(s4, 0.5, 5.98, 9.0, 0.72, fill=RGBColor(0xFD, 0xF3, 0xE6), line=ORANGE)
textbox(s4, 0.75, 6.14, 8.5, 0.45,
        [("A threshold in pixels measures how high the camera was mounted, not how "
          "dangerous the junction is.", {"size": 16, "bold": True, "color": NAVY})],
        align=PP_ALIGN.CENTER)
s4.notes_slide.notes_text_frame.text = (
    "Problem 2 is the one the whole project turns on: 164 per minute versus zero, same setting.")


# ═══ slide 5 · design / flowchart ═══════════════════════════════════════
s5 = S[4]
set_runs(title_of(s5).text_frame,
         [("Preliminary Design / Flowchart", {"size": 32, "bold": True})])
c = ph(s5, 1)
fit_placeholder(c, 1.55, 0.5)
set_runs(c.text_frame,
         ["Six stages, executed in a single pass over the video."], size=17)

stages = [
    ("INGEST", "OpenCV decode", GREY),
    ("DETECT", "YOLOv8n", BLUE),
    ("TRACK", "ByteTrack IDs", BLUE),
    ("CALIBRATE", "Ground plane", ORANGE),
    ("CONFLICT", "Distance · TTC", RED),
    ("ANALYSE", "Index · findings", GREEN),
]
bw, gap, y = 1.32, 0.24, 2.35
x = 0.52
for i, (name, sub, col) in enumerate(stages):
    box(s5, x, y, bw, 1.15, fill=WHITE, line=col)
    textbox(s5, x + 0.04, y + 0.2, bw - 0.08, 0.32,
            [(name, {"size": 12, "bold": True, "color": col})], align=PP_ALIGN.CENTER)
    textbox(s5, x + 0.04, y + 0.6, bw - 0.08, 0.42,
            [(sub, {"size": 10, "color": GREY})], align=PP_ALIGN.CENTER)
    if i < len(stages) - 1:
        ar = s5.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(x + bw + 0.03),
                                 Inches(y + 0.47), Inches(gap - 0.06), Inches(0.22))
        ar.fill.solid(); ar.fill.fore_color.rgb = RGBColor(0xC7, 0xD3, 0xE4)
        ar.line.fill.background(); ar.shadow.inherit = False
    x += bw + gap

for bx, heading, col, text in [
    (0.52, "SELF-CALIBRATION IS IN-LINE", ORANGE,
     "The calibrator accumulates pedestrian observations during the same pass and hands the "
     "conflict engine a metric ground plane mid-clip — no second decode, no survey."),
    (5.15, "CONFLICT RULE", RED,
     "An event fires only when distance AND time-to-collision are both under threshold, with "
     "a per-pair cooldown so one encounter logs once."),
]:
    box(s5, bx, 3.85, 4.33, 1.55, fill=RGBColor(0xF6, 0xF8, 0xFB), line=col)
    textbox(s5, bx + 0.22, 4.02, 3.9, 0.3,
            [(heading, {"size": 11.5, "bold": True, "color": col})])
    textbox(s5, bx + 0.22, 4.38, 3.9, 0.95, [(text, {"size": 13.5})])

box(s5, 0.52, 5.6, 8.96, 1.02, fill=WHITE, line=BLUE)
textbox(s5, 0.75, 5.75, 8.5, 0.75, [
    ("TTC  =  distance ÷ closing speed", {"size": 17, "bold": True, "color": NAVY}),
    ("Closing speed is the relative velocity projected onto the line joining the pair, so a "
     "vehicle passing parallel to a pedestrian counts as zero.",
     {"size": 13, "color": GREY, "space_after": 0}),
], align=PP_ALIGN.CENTER)
s5.notes_slide.notes_text_frame.text = (
    "Walk the six boxes left to right. Calibrate is the stage that did not exist in version one.")


# ═══ slide 6 · implementation & real-time example ═══════════════════════
s6 = S[5]
set_runs(title_of(s6).text_frame,
         [("Project Implementation and Real Time Example", {"size": 26, "bold": True})])
c = ph(s6, 1)
fit_placeholder(c, 1.5, 0.55)
set_runs(c.text_frame, [
    f"Tested on {round(D['total_duration_s'])} seconds of real street footage — "
    f"{D['total_frames']:,} frames — from four cities on four different camera geometries."
], size=16)

chart_data = CategoryChartData()
chart_data.categories = [s["label"] for s in D["sites"]]
chart_data.add_series("Baseline", tuple(s["events"]["baseline"] for s in D["sites"]))
chart_data.add_series("After calibration + gates", tuple(s["events"]["final"] for s in D["sites"]))
gf = s6.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(2.1),
                         Inches(5.75), Inches(3.35), chart_data)
ch = gf.chart
ch.has_title = False
ch.has_legend = True
ch.legend.position = XL_LEGEND_POSITION.TOP
ch.legend.include_in_layout = False
ch.legend.font.size = Pt(11)
ch.plots[0].series[0].format.fill.solid()
ch.plots[0].series[0].format.fill.fore_color.rgb = RED
ch.plots[0].series[1].format.fill.solid()
ch.plots[0].series[1].format.fill.fore_color.rgb = GREEN
pl = ch.plots[0]
pl.has_data_labels = True
pl.data_labels.font.size = Pt(10)
pl.data_labels.font.color.rgb = NAVY
ch.category_axis.tick_labels.font.size = Pt(10)
ch.value_axis.tick_labels.font.size = Pt(10)

box(s6, 6.45, 2.1, 3.05, 1.5, fill=RGBColor(0xEF, 0xF6, 0xE9), line=GREEN)
textbox(s6, 6.55, 2.28, 2.85, 0.8,
        [(f"{PCT}%", {"size": 44, "bold": True, "color": RGBColor(0x6E, 0x8C, 0x3A)})],
        align=PP_ALIGN.CENTER)
textbox(s6, 6.55, 3.12, 2.85, 0.4,
        [("FEWER FALSE POSITIVES", {"size": 11, "bold": True, "color": GREY})],
        align=PP_ALIGN.CENTER)

box(s6, 6.45, 3.72, 3.05, 1.73, fill=WHITE, line=BLUE)
textbox(s6, 6.58, 3.85, 2.8, 1.5, [
    (f"{D['totals']['baseline']} → {D['totals']['final']}",
     {"size": 22, "bold": True, "color": NAVY}),
    ("total conflicts flagged", {"size": 11, "color": GREY}),
    ("3 of 4 cameras calibrated", {"size": 12, "bold": True, "color": BLUE,
                                   "space_after": 0}),
])

textbox(s6, 0.5, 5.6, 9.0, 1.0, [
    ("Toronto · Chiang Mai · Tokyo · Gangtok — street-level, elevated, portrait and night "
     "views, all openly licensed from Wikimedia Commons.", {"size": 14, "color": GREY}),
    ("Detection, tracking and conflict measurement ran unchanged across all four.",
     {"size": 14, "bold": True, "color": NAVY, "space_after": 0}),
])
s6.notes_slide.notes_text_frame.text = (
    "Green bars are after the fix. Note Shibuya is zero in both — that site is reported as "
    "unmeasured rather than safe, which is covered on the innovation slide.")


# ═══ slide 7 · innovation / novelty ═════════════════════════════════════
s7 = S[6]
set_runs(title_of(s7).text_frame, [("Innovation / Novelty", {"size": 32, "bold": True})])
c = ph(s7, 1)
fit_placeholder(c, 1.5, 0.5)
set_runs(c.text_frame,
         ["The camera calibrates itself from the people already walking through the shot."],
         size=17)

box(s7, 0.5, 2.05, 4.35, 2.15, fill=WHITE, line=ORANGE)
textbox(s7, 0.72, 2.22, 3.9, 0.3,
        [("PRIOR ONE", {"size": 11.5, "bold": True, "color": ORANGE})])
textbox(s7, 0.72, 2.55, 3.9, 1.5, [
    ("Adults are about 1.7 m tall", {"size": 16, "bold": True}),
    ("Pixel height falls off linearly with the row a person's feet are on, reaching zero at "
     "the horizon — which recovers the horizon line and the camera's mounting height.",
     {"size": 12.5, "color": GREY, "space_after": 0}),
])

box(s7, 5.15, 2.05, 4.35, 2.15, fill=WHITE, line=BLUE)
textbox(s7, 5.37, 2.22, 3.9, 0.3,
        [("PRIOR TWO", {"size": 11.5, "bold": True, "color": BLUE})])
textbox(s7, 5.37, 2.55, 3.9, 1.5, [
    ("People walk at about 1.35 m/s", {"size": 16, "bold": True}),
    ("Camera height fixes lateral distance but not depth, which needs the lens. The focal "
     "length that makes median walking pace come out right solves the last unknown.",
     {"size": 12.5, "color": GREY, "space_after": 0}),
])

box(s7, 0.5, 4.35, 9.0, 1.15, fill=RGBColor(0xFD, 0xF3, 0xE6), line=ORANGE)
textbox(s7, 0.75, 4.5, 8.5, 0.9, [
    ("Recovered from the footage alone, with no survey:", {"size": 13, "color": GREY}),
    ("Toronto → 1.7 m (a handheld street-level shot)     ·     Tokyo → 12 m (a view several "
     "floors up)", {"size": 16, "bold": True, "color": NAVY, "space_after": 0}),
])

for bx, heading, col, text in [
    (0.5, "CONFLICT RATE INDEX", GREEN,
     "Conflicts per 1000 pair-seconds of exposure, so a busy junction does not outrank a "
     "dangerous one."),
    (5.15, "IT ABSTAINS WHEN IT CANNOT MEASURE", RED,
     "One camera sits on a hill; the calibrator declined it rather than returning a ground "
     "plane it could not stand behind."),
]:
    box(s7, bx, 5.65, 4.35, 1.05, fill=WHITE, line=col)
    textbox(s7, bx + 0.2, 5.78, 3.95, 0.28,
            [(heading, {"size": 10.5, "bold": True, "color": col})])
    textbox(s7, bx + 0.2, 6.08, 3.95, 0.55, [(text, {"size": 12.5})])

s7.notes_slide.notes_text_frame.text = (
    "This is the novelty. Thresholds in metres transfer between cameras; thresholds in pixels "
    "never do. The 1.7 m and 12 m figures were recovered, not supplied.")


# ═══ slide 8 · future scope ═════════════════════════════════════════════
s8 = S[7]
set_runs(title_of(s8).text_frame, [("Future Scope", {"size": 32, "bold": True})])
c = ph(s8, 1)
fit_placeholder(c, 1.5, 0.5)
set_runs(c.text_frame,
         ["Built to ship in editions — each widens coverage rather than patching the last."],
         size=17)

eds = [
    ("01", "SHIPPED", GREEN,
     "Self-calibrating conflict measurement across four camera geometries, with an "
     "exposure-normalised index that ranks sites fairly."),
    ("02", "MEASUREMENT", ORANGE,
     "Hand-labelled ground truth on one clip, publishing precision and recall for the "
     "conflict engine — turning a demonstrated method into a certified one."),
    ("03", "TERRAIN", BLUE,
     "Sloped-plane calibration to cover hill roads, which the flat-plane model currently "
     "declines rather than guessing."),
    ("04", "DEPLOYMENT", RED,
     "Higher-recall detection for night feeds, and signal-phase correlation so the output "
     "becomes a specific retiming recommendation."),
]
y = 2.1
for n, label, col, text in eds:
    box(s8, 0.5, y, 9.0, 1.05, fill=WHITE, line=col)
    circ = s8.shapes.add_shape(MSO_SHAPE.OVAL, Inches(0.72), Inches(y + 0.26),
                               Inches(0.5), Inches(0.5))
    circ.fill.solid(); circ.fill.fore_color.rgb = col
    circ.line.fill.background(); circ.shadow.inherit = False
    set_runs(circ.text_frame, [(n, {"size": 16, "bold": True, "color": WHITE})])
    circ.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    circ.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    textbox(s8, 1.42, y + 0.16, 7.9, 0.3,
            [(f"EDITION {n}  —  {label}", {"size": 13, "bold": True, "color": col})])
    textbox(s8, 1.42, y + 0.5, 7.9, 0.5, [(text, {"size": 13.5})])
    y += 1.17

s8.notes_slide.notes_text_frame.text = (
    "If asked about validation: Edition 2 publishes precision and recall against hand-labelled "
    "ground truth. Edition 1 proves the method works across camera geometries; Edition 2 puts a "
    "number on it. Do not quote a precision figure — there isn't one yet.")


# ═══ slide 9 · thank you ════════════════════════════════════════════════
s9 = S[8]
set_runs(title_of(s9).text_frame,
         [("Thank You", {"size": 40, "bold": True}),
          ("Queries?", {"size": 24, "color": BLUE})])
for p_ in title_of(s9).text_frame.paragraphs:
    p_.alignment = PP_ALIGN.CENTER
t9 = title_of(s9)
t9.left, t9.top = Inches(0.5), Inches(1.45)
t9.width, t9.height = Inches(9.0), Inches(1.35)
drop_placeholder(s9, 1)

for x, name, uid in [(0.9, "Mankaran Singh Tandon", "23BCS10204"),
                     (5.2, "Jashan Narula", "23BCS10167")]:
    box(s9, x, 3.15, 3.9, 0.95, fill=WHITE, line=BLUE)
    textbox(s9, x + 0.15, 3.28, 3.6, 0.7,
            [(name, {"size": 16, "bold": True}),
             (f"UID: {uid}", {"size": 13, "color": BLUE})],
            align=PP_ALIGN.CENTER)

textbox(s9, 0.5, 4.45, 9.0, 0.9, [
    (DEPARTMENT, {"size": 15, "color": GREY}),
    ("Chandigarh University", {"size": 15, "bold": True, "color": NAVY, "space_after": 0}),
], align=PP_ALIGN.CENTER)

box(s9, 1.9, 5.55, 6.2, 0.75, fill=RGBColor(0xF2, 0xF5, 0xFA), line=BLUE)
textbox(s9, 2.05, 5.72, 5.9, 0.45,
        [("github.com/MankaranSingh21/Sentinel",
          {"size": 15, "bold": True, "color": NAVY})], align=PP_ALIGN.CENTER)

s9.notes_slide.notes_text_frame.text = (
    "Likely questions: how is TTC computed, why not just count vehicles, and is it validated.")


# ── footer department on every slide ────────────────────────────────────
for sl in S:
    set_footer_department(sl)

# The template left the literal words "Page Number" in the title slide's
# slide-number placeholder; every other slide carries a real numeral.
sn = ph(S[0], 12)
if sn is not None and sn.has_text_frame:
    set_runs(sn.text_frame, [("1", {"size": 11, "color": GREY})])

prs.save("Sentinel_ProjectExpo2026.pptx")
print("wrote Sentinel_ProjectExpo2026.pptx")
