#!/usr/bin/env python3
"""Regression checks for the renderer's text measurement and fit rules.

Run: python3 tests/test_measure.py   (from the skill directory, or anywhere)

Covers: the bundled Inter metrics load; measured wrapping matches what Google
Slides showed for a real deck; the no-font fallback never under-estimates;
references/example.json and tests/limits.json (every block at its guidance word ceiling
in its narrowest layout) build with a clean fit report; over-full content is
rejected with an actionable error; the wireframe preview renders; themes load,
override per spec, and make the logo optional.
"""

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL / "scripts"))

import build_deck as bd  # noqa: E402
import preview_deck as pv  # noqa: E402
from pptx.util import Inches  # noqa: E402

FAILURES = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILURES.append(msg)


def build(spec, spec_dir):
    bd.SPEC_DIR = Path(spec_dir)
    out = Path(tempfile.mkdtemp()) / "out.pptx"
    count, notes = bd.build(spec, out)
    return out, count, notes


def expect_error(spec, fragment):
    try:
        build(spec, HERE)
    except bd.SpecError as e:
        check(fragment in str(e), f"rejected with a message naming {fragment!r}: {e}")
        return
    check(False, f"expected a SpecError mentioning {fragment!r}")


def minimal(slide):
    return {"title": "T", "agenda": [], "slides": [slide]}


# 1. Fonts and metrics -------------------------------------------------------
check(bd._font(False) is not None and bd._font(True) is not None,
      "bundled Inter Regular and Bold load through Pillow")
check(1.15 < bd.LINE_H < 1.30, f"Inter line height read from the TTF ({bd.LINE_H:.2f} em)")

# 2. Measured wrap matches a real render. The user's Google Slides screenshot
#    of the old renderer showed this body at 11 pt in a 2.07 in box as
#    "One fault at a time, under" / "load, normally at TPL".
body = "One fault at a time, under load, normally at TPL"
lines = bd._wrap(body, 11, Inches(2.07))
check(lines == ["One fault at a time, under", "load, normally at TPL"],
      f"wrap matches the observed Google Slides render: {lines}")

# 3. Fallback estimate is never shorter than the measurement -----------------
samples = [body, "High Availability assessment of every resource and its zones",
           "CHECKOUT AVAILABILITY TARGET MET", "SGD 1.2m", "A" * 40]
measured = [int(bd._text_h(s, 12, Inches(2.0))) for s in samples]
saved = dict(bd._FONT_CACHE)
bd._FONT_CACHE.update({False: None, True: None})
bd._font_warned = True
estimated = [int(bd._text_h(s, 12, Inches(2.0))) for s in samples]
bd._FONT_CACHE.clear()
bd._FONT_CACHE.update(saved)
check(all(e >= m for e, m in zip(estimated, measured)),
      "no-font fallback estimates at least the measured height")

# 4. Process geometry keeps text out of the notch ----------------------------
steps = {"steps": [{"title": "Assess", "body": body}] * 4}
step_w, h, cells = bd._process_geometry(steps, bd.SLIDE_W - 2 * bd.MARGIN)
notch = bd.PROCESS_ADJ * min(int(step_w), int(h))
check(all(left >= notch for left, _, _ in cells[1:]),
      "chevron text starts right of the notch")
check(all(left + tw <= int(step_w) - notch for left, tw, _ in cells),
      "chevron text ends left of the point")

# 5. Reference decks build with a clean fit report ---------------------------
example = json.loads((SKILL / "references" / "example.json").read_text())
out, count, notes = build(example, SKILL / "references")
check(count == 15 and not notes, f"references/example.json: {count} slides, fit notes: {notes}")

limits = json.loads((HERE / "limits.json").read_text())
out, count, notes = build(limits, HERE)
check(not notes, f"limits.json (every block at its word ceiling) builds clean; notes: {notes}")

# 6. Over-full content is rejected with a message that says what to trim ----
long_body = " ".join(["word"] * 30)
expect_error(minimal({"type": "content", "title": "Process cap.",
                      "blocks": [{"block": "process", "steps": [
                          {"title": "Assess", "body": long_body}] * 4}]}),
             "process step")
expect_error(minimal({"type": "content", "title": "KPI cap.",
                      "blocks": [{"block": "kpis", "tiles": [
                          {"value": "SGD 1,234,567 per month", "label": "Spend"}] * 4}]}),
             "kpi value")
expect_error({"title": "T", "agenda": [], "slides": [
    {"type": "section", "title": " ".join(["Section"] * 45)}]}, "section title")
expect_error({"title": "T", "agenda": [" ".join(["agenda"] * 40)],
              "slides": [{"type": "quote", "text": "Q"}]}, "agenda item")
expect_error({"title": " ".join(["Title"] * 25), "agenda": [],
              "slides": [{"type": "quote", "text": "Q"}]}, "deck title")
expect_error(minimal({"type": "content", "title": "Too tall.",
                      "blocks": [{"block": "text", "body": " ".join(["word"] * 900)}]}),
             "too tall")

# 7. Sparse slides are reported, not rejected --------------------------------
out, count, notes = build(minimal({"type": "content", "title": "Light.",
                                   "blocks": [{"block": "text", "body": "One line."}]}), HERE)
check(any("fills" in n for n in notes), f"light slide gets a fit note: {notes}")

# 8. Wireframe preview renders the limits deck --------------------------------
images = pv.render_wireframe(out, width_px=640)
check(len(images) == count, "wireframe preview renders every slide")

# 9. Themes ------------------------------------------------------------------
from pptx import Presentation  # noqa: E402

default = bd.load_theme(bd.DEFAULT_THEME)
check(set(bd.THEME_COLORS) <= set(default["colors"]) and not default.get("logo"),
      f"default theme {default.get('name')!r} loads with every colour and no logo")


def title_fill(pptx):
    """Colour of the full-bleed ground on the title slide."""
    return str(Presentation(str(pptx)).slides[0].shapes[0].fill.fore_color.rgb)


def pictures(pptx):
    return sum(1 for sl in Presentation(str(pptx)).slides
               for sh in sl.shapes if sh.shape_type == 13)  # MSO_SHAPE_TYPE.PICTURE


deck = {"title": "Themed", "agenda": [],
        "slides": [{"type": "quote", "text": "Q"}]}
out, _, _ = build(deck, HERE)
check(title_fill(out) == default["colors"]["ink"].lstrip("#").upper() and pictures(out) == 0,
      "a deck builds with the default theme and places no logo")

tmp = Path(tempfile.mkdtemp())
custom = json.loads(json.dumps(default))
custom["colors"]["ink"] = "#123456"
custom["logo"] = "logo.png"
from PIL import Image  # noqa: E402
Image.new("RGB", (40, 10), "red").save(tmp / "logo.png")
(tmp / "theme.json").write_text(json.dumps(custom))
out, _, _ = build(dict(deck, theme="theme.json"), tmp)
check(title_fill(out) == "123456" and pictures(out) == 1,
      "a spec-level theme overrides the colours and places its logo on white grounds only")

custom["logo"] = "missing.png"
(tmp / "theme.json").write_text(json.dumps(custom))
try:
    build(dict(deck, theme="theme.json"), tmp)
    check(False, "a theme naming a missing logo is rejected")
except bd.SpecError as e:
    check("logo missing" in str(e), f"a theme naming a missing logo is rejected: {e}")

custom["colors"]["accent"] = "red"
(tmp / "theme.json").write_text(json.dumps(custom))
try:
    build(dict(deck, theme="theme.json"), tmp)
    check(False, "a theme with a non-hex colour is rejected")
except bd.SpecError as e:
    check("colors.accent" in str(e), f"a theme with a non-hex colour is rejected: {e}")

bd.apply_theme(default)
check(bd._icon_png("check", "red") == bd._icon_png("check", "accent"),
      "old icon colour names still map to theme roles")

print()
if FAILURES:
    sys.exit(f"{len(FAILURES)} check(s) failed")
print("all checks passed")
