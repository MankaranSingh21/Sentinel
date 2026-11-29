"""Geometric QA for the deck.

LibreOffice is not installed here, so the usual render-and-look pass is not
available. This checks the same defect classes the visual pass looks for —
out-of-bounds shapes, thin margins, text-on-text overlap, and text too long
for its box — directly from the shape geometry.

The overflow estimate is approximate by nature: it models average glyph
width rather than measuring a real font. It is tuned to flag gross
overflow, not to certify tight fits.
"""
import sys
from pptx import Presentation
from pptx.util import Emu

DECK = "Sentinel_ProjectExpo2026.pptx"
SLIDE_W, SLIDE_H = 10.0, 7.5
MARGIN_MIN = 0.20
EMU = 914400.0

issues = []


def inches(v):
    return (v or 0) / EMU


def box(sh):
    return (inches(sh.left), inches(sh.top),
            inches(sh.width), inches(sh.height))


def text_of(sh):
    if not getattr(sh, "has_text_frame", False):
        return ""
    return "\n".join(p.text for p in sh.text_frame.paragraphs).strip()


def max_font(sh):
    best = 0
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size:
                best = max(best, r.font.size.pt)
    return best or 14


def est_height(text, width_in, pt):
    """Rough rendered height. Average glyph ~0.5em wide; line box ~1.3em."""
    if not text:
        return 0.0
    usable = max(width_in, 0.3)
    cpl = max(int(usable * 72 / (pt * 0.5)), 1)
    lines = 0
    for para in text.split("\n"):
        lines += max(1, -(-len(para) // cpl))
    return lines * pt * 1.30 / 72


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    ix = min(ax + aw, bx + bw) - max(ax, bx)
    iy = min(ay + ah, by + bh) - max(ay, by)
    return ix, iy


prs = Presentation(DECK)
for idx, slide in enumerate(prs.slides, 1):
    texts = []
    for sh in slide.shapes:
        # footer / date / slide-number come from the template master
        if sh.is_placeholder and sh.placeholder_format.idx in (10, 11, 12):
            continue
        x, y, w, h = box(sh)

        # 1 — off-slide or past the edge
        if x < -0.01 or y < -0.01 or x + w > SLIDE_W + 0.01 or y + h > SLIDE_H + 0.01:
            issues.append(
                f"slide {idx}: OUT OF BOUNDS  {sh.shape_type}  "
                f"x={x:.2f} y={y:.2f} w={w:.2f} h={h:.2f}  "
                f"(right={x+w:.2f}/{SLIDE_W}, bottom={y+h:.2f}/{SLIDE_H})"
                + (f'  "{text_of(sh)[:40]}"' if text_of(sh) else "")
            )
        # 2 — too close to an edge. A full-width box holding centred text
        #     is not a margin violation: the glyphs sit in the middle.
        elif (min(x, y, SLIDE_W - (x + w), SLIDE_H - (y + h)) < MARGIN_MIN
              and not (x < 0.02 and w > SLIDE_W - 0.05)):
            issues.append(
                f"slide {idx}: TIGHT MARGIN   gap="
                f"{min(x, y, SLIDE_W-(x+w), SLIDE_H-(y+h)):.2f}\"  "
                f"x={x:.2f} y={y:.2f} w={w:.2f} h={h:.2f}"
                + (f'  "{text_of(sh)[:40]}"' if text_of(sh) else "")
            )

        t = text_of(sh)
        if t:
            pt = max_font(sh)
            need = est_height(t, w, pt)
            # allow generous slack: the estimate is coarse and autofit is off
            if need > h * 1.45 and need - h > 0.16:
                issues.append(
                    f"slide {idx}: TEXT MAY OVERFLOW  box h={h:.2f}\" "
                    f"est={need:.2f}\" @{pt:.0f}pt  \"{t[:52]}\""
                )
            texts.append((box(sh), t, pt))

    # 3 — text sitting on other text (cards under text are fine and skipped,
    #     since only text-bearing shapes are compared)
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            ix, iy = overlap(texts[i][0], texts[j][0])
            if ix > 0.10 and iy > 0.10:
                issues.append(
                    f"slide {idx}: TEXT OVERLAP  {ix:.2f}x{iy:.2f}\"  "
                    f'"{texts[i][1][:26]}" / "{texts[j][1][:26]}"'
                )

print(f"{len(prs.slides)} slides checked")
if issues:
    print(f"\n{len(issues)} issue(s):\n")
    for m in issues:
        print("  " + m)
    sys.exit(1)
print("no geometry issues found")
