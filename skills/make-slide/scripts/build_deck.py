#!/usr/bin/env python3
"""Render a 16:9 slide deck (.pptx) from a deck-spec JSON.

Usage: python3 build_deck.py <spec.json> [output.pptx]
       python3 build_deck.py --icons

All layout and typography live here and the colours and optional logo come
from a theme file (assets/theme.json, or the spec's "theme" path); the spec
supplies only content. A spec that breaks the house rules (caps, slide height, 11 pt floor,
text that overflows its container) fails with an error naming the slide and
what to trim. After a successful build, a fit report lists any container that
is nearly full or any slide that is mostly empty.

Text is measured with the bundled Inter font metrics (assets/fonts), so every
box, chevron, tile and table row is sized from the words it actually holds.

Spec schema: references/guidance.md. Worked example: references/example.json.
"""

import json
import sys
import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION,
                             XL_LEGEND_POSITION)
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

# ---------------------------------------------------------------- theme ----
# Colours and the optional logo come from a theme file, never from the spec
# or per-deck edits here. apply_theme() sets the module-level colours below.

FONT = "Inter"  # Google Font; maps cleanly on PowerPoint, Google Slides, Keynote

THEME_COLORS = ("ink", "secondary", "tertiary", "accent", "muted", "tile", "white")


def _rgb(hex_str):
    return RGBColor.from_string(hex_str.lstrip("#").upper())


def _mix(color, pct):
    """`pct` of `color` over white, as a tint for grounds and rules."""
    return RGBColor(*(round(255 - (255 - c) * pct) for c in color))


def load_theme(path):
    """Read and validate a theme file. Relative logo paths resolve against it."""
    import re
    path = Path(path)
    try:
        theme = json.loads(path.read_text())
    except FileNotFoundError:
        raise SpecError(f"theme file not found: {path}")
    except json.JSONDecodeError as e:
        raise SpecError(f"theme file {path} is not valid JSON: {e}")
    colors = theme.get("colors") or {}
    for key in THEME_COLORS:
        val = colors.get(key)
        if not isinstance(val, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", val):
            raise SpecError(f"theme {path}: colors.{key} must be a #RRGGBB value, got {val!r}")
    for val in theme.get("svg_extra") or []:
        if not isinstance(val, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", val):
            raise SpecError(f"theme {path}: svg_extra value {val!r} is not #RRGGBB")
    if theme.get("font", "Inter") != "Inter":
        raise SpecError(f"theme {path}: only the bundled Inter font is supported "
                        "(text is measured with its metrics)")
    for key in ("logo", "logo_on_dark"):
        if theme.get(key):
            logo = Path(theme[key])
            theme[key] = logo if logo.is_absolute() else path.resolve().parent / logo
    return theme


def apply_theme(theme):
    """Set the renderer's colours and logo from a loaded theme."""
    global THEME, INK, SECONDARY, TERTIARY, ACCENT, MUTED, WHITE, TILE_BG
    global ON_DARK_SOFT, CHART_MUTE, HAIRLINE, ROW_ALT, ICON_COLORS
    THEME = theme
    c = {k: _rgb(theme["colors"][k]) for k in THEME_COLORS}
    INK = c["ink"]              # headings, body, primary data, title-slide ground
    SECONDARY = c["secondary"]  # 2nd process shade and chart series, title-slide shape
    TERTIARY = c["tertiary"]    # 3rd process shade and chart series
    ACCENT = c["accent"]        # emphasis only: rules, kickers, deltas, highlights
    MUTED = c["muted"]          # labels, captions, sources, 4th chart series
    TILE_BG = c["tile"]         # KPI tiles, callouts, ghost numbers
    WHITE = c["white"]
    # Tints of ink (grounds and rules only).
    ON_DARK_SOFT = _mix(INK, 0.20)  # subtitle text on an ink ground
    CHART_MUTE = _mix(INK, 0.25)    # non-highlighted data points
    HAIRLINE = _mix(INK, 0.10)      # rules, timeline track
    ROW_ALT = _mix(INK, 0.03)       # table banding
    ICON_COLORS = {k: theme["colors"][k] for k in
                   ("ink", "secondary", "tertiary", "accent", "muted", "white")}


# Older icon colour names, kept so existing specs still build.
_ICON_COLOR_ALIASES = {"blue": "ink", "navy": "ink", "light-blue": "tertiary",
                       "red": "accent", "grey": "muted"}

# Theme logo width: 1.9 in ≈ 137 px on Google Slides' 960 px canvas. The
# footer zone below CONTENT_BOTTOM is reserved whether or not a logo is set,
# so a deck that fits keeps fitting when the theme changes.
LOGO_W = Inches(1.9)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN = Inches(0.75)
CONTENT_BOTTOM = SLIDE_H - Inches(1.1)   # footer: logo zone and page number
ROW_GAP = Inches(0.5)
GUTTER = Inches(0.55)

MIN_CONTENT_PT = 11  # hard floor for key content (org requirement)

MAX_POINTS = 4       # columns / tiles / steps / icon items per block
MAX_TIMELINE = 6
MAX_TABLE_ROWS = 6
MAX_TABLE_COLS = 4
MAX_BLOCKS = 6       # backstop; the height check is the real gate

# Fit report thresholds.
WRAP_SLACK = 0.06    # text must still fit its box if rendered this much wider
FILL_SPARSE = 0.25   # a slide using less of the canvas than this looks empty

CHART_TYPES = {
    "column": XL_CHART_TYPE.COLUMN_CLUSTERED,
    "bar": XL_CHART_TYPE.BAR_CLUSTERED,
    "line": XL_CHART_TYPE.LINE,
    "pie": XL_CHART_TYPE.PIE,
}

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONTS = ASSETS / "fonts"
SPEC_DIR = Path.cwd()  # set in main(); relative asset paths resolve against it
DEFAULT_THEME = ASSETS / "theme.json"


class SpecError(Exception):
    pass


apply_theme(load_theme(DEFAULT_THEME))


# ------------------------------------------------------------ measuring ----
# Text is wrapped with the real Inter metrics (Pillow + the bundled TTFs), the
# same face PowerPoint and Google Slides use for the deck, so a measured height
# is what the slide will show. Without the fonts the renderer falls back to a
# generous character-count estimate and says so once.

_FONT_PX = 1000          # metrics are read at this pixel size and scaled
_FONT_CACHE = {}
_font_warned = False
LINE_H = 1.22            # Inter ascent + descent in em; re-read from the TTF
LINE_SAFETY = 1.04       # small margin for renderer differences after import


def _font(bold=False):
    """Pillow face for the bundled Inter weight, or None when unavailable."""
    global _font_warned, LINE_H
    key = bool(bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    face = None
    path = FONTS / ("Inter-Bold.ttf" if bold else "Inter-Regular.ttf")
    try:
        from PIL import ImageFont
        if path.exists():
            face = ImageFont.truetype(str(path), _FONT_PX)
            asc, desc = face.getmetrics()
            LINE_H = (asc + desc) / _FONT_PX
    except ImportError:
        face = None
    if face is None and not _font_warned:
        print(f"warning: {path} not available — text is estimated, not "
              "measured, so layout may drift", file=sys.stderr)
        _font_warned = True
    _FONT_CACHE[key] = face
    return face


def _text_w(text, size, bold=False):
    """Width (EMU) of one unwrapped line of `text` at `size` pt."""
    face = _font(bold)
    if face is None:  # generous: Inter averages ~0.47 em/char in sentences, ~0.62 in capitals
        return Emu(int(len(text) * size * 0.62 * 12700))
    return Emu(int(face.getlength(text) / _FONT_PX * size * 12700))


def _wrap(text, size, width, bold=False):
    """Greedy word-wrap of `text` at `size` pt into `width` EMU, the way the
    slide renderer wraps it. Returns the lines. A word wider than the box
    breaks mid-word, as it does on the slide."""
    width = max(int(width), 1)
    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        if not words:
            lines.append("")
            continue
        cur = ""
        for word in words:
            cand = word if not cur else f"{cur} {word}"
            if _text_w(cand, size, bold) <= width:
                cur = cand
                continue
            if cur:
                lines.append(cur)
            while len(word) > 1 and _text_w(word, size, bold) > width:
                cut = len(word) - 1
                while cut > 1 and _text_w(word[:cut], size, bold) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            cur = word
        lines.append(cur)
    return lines


def _lines_h(n, size):
    """Height (EMU) of `n` lines at `size` pt."""
    return Emu(int(n * size * LINE_H * LINE_SAFETY * 12700))


def _text_h(text, size, width, bold=False):
    """Height (EMU) `text` occupies when wrapped at `size` pt in `width` EMU."""
    return _lines_h(len(_wrap(text, size, width, bold)), size)


# Fit report: filled during the build, printed by main().
_FIT_NOTES = []
_SLIDE_NO = 0  # current slide, set by _blank_slide


def _fit(text, size, width, box_h, what, hint, *, bold=False):
    """Measure `text` against the inner box it renders in. Overflow is a
    SpecError; a nearly full box is noted for the fit report. Returns the
    measured text height (EMU)."""
    lines = _wrap(text, size, width, bold)
    h = _lines_h(len(lines), size)
    room = max(1, int(int(box_h) / int(_lines_h(1, size))))
    if h > box_h:
        raise SpecError(f"slide {_SLIDE_NO}: {what} needs {len(lines)} lines at "
                        f"{size} pt but its box fits {room} — {hint}")
    # Text that would need one more line if it rendered slightly wider (a
    # different Inter build after import, say) is one re-wrap from overflow.
    if len(_wrap(text, size, int(width) * (1 - WRAP_SLACK), bold)) > room:
        _FIT_NOTES.append(f"slide {_SLIDE_NO}: {what} fills its box ({len(lines)} of "
                          f"{room} lines, no room for a re-wrap) — {hint}")
    return h


# ------------------------------------------------------------- helpers ----
def _blank_slide(prs):
    global _SLIDE_NO
    s = prs.slides.add_slide(prs.slide_layouts[6])  # 6 = Blank
    _SLIDE_NO = len(prs.slides)
    return s


def _fill(shape, color):
    shape.fill.solid()
    shape.fill.fore_color.rgb = color
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _rect(slide, x, y, w, h, color, shape=MSO_SHAPE.RECTANGLE):
    return _fill(slide.shapes.add_shape(shape, x, y, w, h), color)


def _text(slide, x, y, w, h, runs_per_para, *, anchor=MSO_ANCHOR.TOP,
          align=PP_ALIGN.LEFT, wrap=True, content=True):
    """Add a textbox. runs_per_para: list of paragraphs, each a list of
    (text, size_pt, color, bold) tuples. content=True enforces the 11 pt floor."""
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = wrap
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, runs in enumerate(runs_per_para):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align
        for text, size, color, bold in runs:
            if content and size < MIN_CONTENT_PT:
                raise SpecError(
                    f"internal: content text {size}pt below the {MIN_CONTENT_PT}pt floor: {text!r}")
            run = para.add_run()
            run.text = text
            run.font.name = FONT
            run.font.size = Pt(size)
            run.font.color.rgb = color
            run.font.bold = bold
    return box


def _corner_arc(slide, color):
    """Title-slide accent: a large circle centred on the bottom-right corner,
    so a quarter of it shows on the slide."""
    d = Inches(5.0)
    return _fill(slide.shapes.add_shape(MSO_SHAPE.OVAL, SLIDE_W - d // 2,
                                        SLIDE_H - d // 2, d, d), color)


def _logo(slide, on_dark=False, x=Inches(0.55), y=None):
    """Theme logo, bottom-left: `logo` on white grounds, `logo_on_dark` on
    dark ones. Nothing is placed when the theme names none. Never redrawn —
    a named logo whose file is missing is an error."""
    img = THEME.get("logo_on_dark" if on_dark else "logo")
    if not img:
        return
    if not Path(img).exists():
        raise SpecError(f"theme logo missing: {img}. A logo must never be "
                        "recreated — see assets/README.md")
    if y is None:
        y = SLIDE_H - Inches(0.78)
    slide.shapes.add_picture(str(img), x, y, width=LOGO_W)


def _page_number(slide, n):
    _text(slide, SLIDE_W - Inches(0.9), SLIDE_H - Inches(0.5), Inches(0.5),
          Inches(0.3), [[(str(n), 10, MUTED, False)]], align=PP_ALIGN.RIGHT,
          content=False)


def _hairline(slide, x, y, w):
    return _rect(slide, x, y, w, Emu(9525), HAIRLINE)  # ~0.75pt


def _require(d, keys, what):
    for k in keys:
        if k not in d or d[k] in (None, "", []):
            raise SpecError(f"'{what}' is missing required field '{k}'")


def _cap(items, limit, what, where):
    if len(items) > limit:
        raise SpecError(
            f"'{where}' has {len(items)} {what}; the house limit is {limit}. "
            f"Split the content across slides — one clear message per slide.")
    if not items:
        raise SpecError(f"'{where}' has no {what}")


# ---------------------------------------------------------------- icons ----
_ICON_CACHE = {}


def _available_icons():
    return sorted(p.stem for p in (ASSETS / "icons").glob("*.svg"))


def _rasterize_svg(svg_string, width_px):
    """SVG → PNG bytes via resvg_py (pure-wheel, no native deps)."""
    try:
        import resvg_py
    except ImportError:
        raise SpecError("SVG rendering needs the 'resvg_py' package: "
                        "pip install resvg_py")
    return bytes(resvg_py.svg_to_bytes(svg_string=svg_string, width=width_px))


def _icon_png(name, color="ink", px=192):
    """Return a PNG path for a bundled icon, tinted to a theme colour."""
    color = _ICON_COLOR_ALIASES.get(color, color)
    if color not in ICON_COLORS:
        raise SpecError(f"icon colour {color!r} not in {sorted(ICON_COLORS)}")
    key = (name, ICON_COLORS[color], px)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    src = ASSETS / "icons" / f"{name}.svg"
    if not src.exists():
        raise SpecError(f"unknown icon {name!r}; bundled icons: "
                        f"{', '.join(_available_icons())}")
    svg = src.read_text().replace("currentColor", ICON_COLORS[color])
    png = _rasterize_svg(svg, px)
    out = Path(tempfile.gettempdir()) / f"make-slide-icon-{name}-{ICON_COLORS[color][1:]}-{px}.png"
    out.write_bytes(png)
    _ICON_CACHE[key] = str(out)
    return str(out)


def _resolve_image(path_str):
    """Resolve an image path (relative to the spec's directory) and return a
    PNG/JPG path pptx can insert — rasterising .svg files transparently."""
    p = Path(path_str)
    if not p.is_absolute():
        p = SPEC_DIR / p
    if not p.exists():
        raise SpecError(f"image not found: {p}")
    if p.suffix.lower() == ".svg":
        png = _rasterize_svg(p.read_text(), 1800)
        out = Path(tempfile.gettempdir()) / ("make-slide-" + p.stem + "-raster.png")
        out.write_bytes(png)
        return str(out)
    return str(p)


# --------------------------------------------------------------- header ----
def _content_header(s, spec, what="content"):
    """Shared header for all content slides: optional red kicker, Dark Blue
    assertion title, short red rule. Returns the y where content starts."""
    _require(spec, ["title"], what)
    y = Inches(0.5)
    title_w = SLIDE_W - 2 * MARGIN
    if spec.get("kicker"):
        kicker = str(spec["kicker"]).upper()
        _fit(kicker, 11, title_w, Inches(0.32), "kicker",
             "keep the kicker to ≤ 3 words", bold=True)
        _text(s, MARGIN, y, title_w, Inches(0.32), [[(kicker, 11, ACCENT, True)]])
        y += Inches(0.4)
    th = _fit(spec["title"], 22, title_w, _lines_h(2, 22), "slide title",
              "the title is a one-sentence assertion of ≤ 15 words", bold=True)
    th = max(th, Inches(0.42))
    _text(s, MARGIN, y, title_w, th, [[(spec["title"], 22, INK, True)]])
    y += th + Inches(0.14)
    _rect(s, MARGIN + Inches(0.02), y, Inches(0.85), Inches(0.05), ACCENT)
    return y + Inches(0.42)


# --------------------------------------------------------------- blocks ----
# Each block kind implements measure(block, width)->EMU and
# render(slide, block, x, y, w). Measure and render share the same geometry
# helpers, so what is budgeted is exactly what is drawn.

COL_GAP = Inches(0.45)


def _cell_w(w, n, gap):
    return Emu(int((w - gap * (n - 1)) / n))


def _column_parts(it, col_w):
    """(title_h, body_h) for a column item."""
    th = _text_h(it["title"], 14, col_w, bold=True)
    bh = _text_h(it["body"], 12, col_w) if it.get("body") else Emu(0)
    return th, bh


def _m_columns(b, w):
    items = b["items"]
    _cap(items, MAX_POINTS, "columns", "columns block")
    col_w = _cell_w(w, len(items), COL_GAP)
    h = Inches(0)
    for it in items:
        _require(it, ["title"], "column")
        ih = Inches(0.045) + Inches(0.2)  # red rule + gap
        if it.get("icon"):
            ih += Inches(0.52) + Inches(0.12)
        th, bh = _column_parts(it, col_w)
        ih += th + Inches(0.12) + bh
        h = max(h, ih)
    return Emu(int(h))


def _r_columns(s, b, x, y, w):
    items = b["items"]
    col_w = _cell_w(w, len(items), COL_GAP)
    cx = x
    for it in items:
        cy = y
        _rect(s, cx, cy, col_w, Inches(0.045), ACCENT)
        cy += Inches(0.045) + Inches(0.2)
        if it.get("icon"):
            s.shapes.add_picture(_icon_png(it["icon"], it.get("icon_color", "ink")),
                                 cx, cy, height=Inches(0.52))
            cy += Inches(0.52) + Inches(0.12)
        th, bh = _column_parts(it, col_w)
        _text(s, cx, cy, col_w, th, [[(it["title"], 14, INK, True)]])
        cy += th + Inches(0.12)
        if it.get("body"):
            _text(s, cx, cy, col_w, bh, [[(it["body"], 12, INK, False)]])
        cx += col_w + COL_GAP


def _icon_parts(it, cell_w):
    lh = _text_h(it["label"], 13, cell_w, bold=True)
    bh = _text_h(it["body"], 11.5, cell_w) if it.get("body") else Emu(0)
    return lh, bh


def _m_icons(b, w):
    items = b["items"]
    _cap(items, MAX_POINTS, "items", "icons block")
    cell_w = _cell_w(w, len(items), COL_GAP)
    h = Inches(0)
    for it in items:
        _require(it, ["icon", "label"], "icon item")
        lh, bh = _icon_parts(it, cell_w)
        ih = Inches(0.7) + Inches(0.18) + lh + Inches(0.1) + bh
        h = max(h, ih)
    return Emu(int(h))


def _r_icons(s, b, x, y, w):
    items = b["items"]
    cell_w = _cell_w(w, len(items), COL_GAP)
    cx = x
    for it in items:
        cy = y
        s.shapes.add_picture(_icon_png(it["icon"], it.get("icon_color", "ink"), px=256),
                             cx, cy, height=Inches(0.7))
        cy += Inches(0.7) + Inches(0.18)
        lh, bh = _icon_parts(it, cell_w)
        _text(s, cx, cy, cell_w, lh, [[(it["label"], 13, INK, True)]])
        cy += lh + Inches(0.1)
        if it.get("body"):
            _text(s, cx, cy, cell_w, bh, [[(it["body"], 11.5, INK, False)]])
        cx += cell_w + COL_GAP


POINT_INDENT = Inches(0.5)


def _m_points(b, w):
    items = b["items"]
    _cap(items, MAX_POINTS, "points", "points block")
    h = Inches(0)
    for p in items:
        h += _text_h(str(p), 13, w - POINT_INDENT) + Inches(0.28)
    return Emu(int(h))


def _r_points(s, b, x, y, w):
    for p in b["items"]:
        _rect(s, x, y + Inches(0.1), Inches(0.28), Inches(0.045), ACCENT)
        th = _text_h(str(p), 13, w - POINT_INDENT)
        _text(s, x + POINT_INDENT, y, w - POINT_INDENT, th,
              [[(str(p), 13, INK, False)]])
        y += th + Inches(0.28)


KPI_GAP = Inches(0.4)
KPI_PAD = Inches(0.32)


def _kpi_tile_h(b):
    # Tiles without deltas are shorter, so KPI rows compose with other blocks.
    return Inches(2.35) if any(t.get("delta") for t in b["tiles"]) else Inches(1.75)


def _m_kpis(b, w):
    _cap(b["tiles"], MAX_POINTS, "tiles", "kpis block")
    h = _kpi_tile_h(b)
    if b.get("source"):
        h += Inches(0.42)
    return h


def _r_kpis(s, b, x, y, w):
    tiles = b["tiles"]
    n = len(tiles)
    tile_w = _cell_w(w, n, KPI_GAP)
    text_w = tile_w - 2 * KPI_PAD
    tile_h = _kpi_tile_h(b)
    label_y = Inches(1.6) if any(t.get("delta") for t in tiles) else Inches(1.12)
    cx = x
    for i, t in enumerate(tiles):
        _require(t, ["value", "label"], "kpi tile")
        value, label = str(t["value"]), str(t["label"]).upper()
        _fit(value, 30, text_w, _lines_h(1, 30), f"kpi value {value!r}",
             f"a value is the number alone and must sit on one line in a "
             f"{n}-tile row — shorten it or use fewer tiles", bold=True)
        if t.get("delta"):
            _fit(str(t["delta"]), 12, text_w, _lines_h(1, 12),
                 f"kpi delta {t['delta']!r}",
                 "keep the delta to direction + comparison on one line", bold=True)
        _fit(label, 11, text_w, Inches(0.55), f"kpi label {label!r}",
             "labels are ≤ 3 words", bold=True)
        box = _rect(s, cx, y, tile_w, tile_h, TILE_BG, MSO_SHAPE.ROUNDED_RECTANGLE)
        box.adjustments[0] = 0.08
        _text(s, cx + KPI_PAD, y + Inches(0.32), text_w, Inches(0.75),
              [[(value, 30, INK, True)]])
        if t.get("delta"):
            _text(s, cx + KPI_PAD, y + Inches(1.12), text_w, Inches(0.35),
                  [[(str(t["delta"]), 12, ACCENT, True)]])
        _text(s, cx + KPI_PAD, y + label_y, text_w, Inches(0.55),
              [[(label, 11, MUTED, True)]])
        cx += tile_w + KPI_GAP
    if b.get("source"):
        _text(s, x, y + tile_h + Inches(0.14), w, Inches(0.35),
              [[(f"Source: {b['source']}", 11, MUTED, False)]])


def _m_chart(b, w):
    _require(b, ["chart"], "chart block")
    if b.get("height"):
        h = float(b["height"])
        if not 2.5 <= h <= 4.6:
            raise SpecError(f"chart block 'height' {h} out of range 2.5–4.6 in")
        return Inches(h)
    return Inches(4.2) if w > Inches(7.5) else Inches(3.7)


def _r_chart(s, b, x, y, w):
    c = b["chart"]
    _require(c, ["kind", "categories", "series"], "chart")
    if c["kind"] not in CHART_TYPES:
        raise SpecError(f"chart kind {c['kind']!r} not in {sorted(CHART_TYPES)}")
    data = CategoryChartData()
    data.categories = c["categories"]
    for series in c["series"]:
        _require(series, ["name", "values"], "chart series")
        if len(series["values"]) != len(c["categories"]):
            raise SpecError(f"series {series['name']!r} has "
                            f"{len(series['values'])} values for "
                            f"{len(c['categories'])} categories")
        data.add_series(series["name"], series["values"])
    highlight_idx = None
    if "highlight" in c:
        if len(c["series"]) > 1:
            raise SpecError("chart highlight needs a single series — with "
                            "multiple series the comparison is the message")
        if c["kind"] == "line":
            raise SpecError("chart highlight is not supported on line charts; "
                            "use column for a highlighted time bucket")
        cats = list(c["categories"])
        h = c["highlight"]
        if isinstance(h, str):
            if h not in cats:
                raise SpecError(f"chart highlight {h!r} is not a category "
                                f"(categories: {cats})")
            highlight_idx = cats.index(h)
        else:
            highlight_idx = int(h)
            if not 0 <= highlight_idx < len(cats):
                raise SpecError(f"chart highlight index {h} out of range for "
                                f"{len(cats)} categories")
    height = _m_chart(b, w)
    frame = s.shapes.add_chart(CHART_TYPES[c["kind"]], x, y, w, height, data)
    chart = frame.chart
    chart.has_title = False
    chart.has_legend = len(c["series"]) > 1
    if chart.has_legend:
        chart.legend.position = XL_LEGEND_POSITION.BOTTOM
        chart.legend.include_in_layout = False
        chart.legend.font.size = Pt(11)
        chart.legend.font.name = FONT
    palette = [INK, SECONDARY, TERTIARY, MUTED]  # accent is reserved for highlight
    if highlight_idx is not None:
        # Mute everything except the message datum (works for pie too).
        for i, point in enumerate(chart.plots[0].series[0].points):
            _fill_chart(point.format,
                        ACCENT if i == highlight_idx else CHART_MUTE)
    elif c["kind"] == "pie":
        for i, point in enumerate(chart.plots[0].series[0].points):
            _fill_chart(point.format, palette[i % len(palette)])
    else:
        for i, series in enumerate(chart.series):
            _fill_chart(series.format, palette[i % len(palette)])
    # Direct labels replace the legend on single-series charts.
    if len(c["series"]) == 1 and c["kind"] != "line":
        plot = chart.plots[0]
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.font.size = Pt(11)
        labels.font.name = FONT
        labels.font.color.rgb = INK
        if c["kind"] == "pie":
            labels.show_category_name = True
            labels.show_value = True
        else:
            labels.show_value = True
            labels.position = XL_LABEL_POSITION.OUTSIDE_END
    try:
        axis_fonts = [chart.category_axis, chart.value_axis]
    except ValueError:  # pie charts have no axes
        axis_fonts = []
    for axis in axis_fonts:
        axis.tick_labels.font.size = Pt(11)
        axis.tick_labels.font.name = FONT
    if c["kind"] in ("column", "bar"):
        chart.value_axis.minimum_scale = 0  # never truncate the baseline


def _fill_chart(fmt, color):
    fmt.fill.solid()
    fmt.fill.fore_color.rgb = color


TABLE_ROW_MIN = Inches(0.55)
TABLE_CELL_MX = Inches(0.15)
TABLE_CELL_MY = Inches(0.08)


def _table_row_heights(b, w):
    """Per-row heights (header first), each grown to hold its tallest cell so
    PowerPoint never auto-grows the table past what the slide budgeted."""
    _require(b, ["columns", "rows"], "table block")
    cols, rows = b["columns"], b["rows"]
    if len(cols) > MAX_TABLE_COLS:
        raise SpecError(f"table has {len(cols)} columns; limit is {MAX_TABLE_COLS}")
    if len(rows) > MAX_TABLE_ROWS:
        raise SpecError(f"table has {len(rows)} rows; limit is {MAX_TABLE_ROWS} — "
                        "move the rest to an appendix slide")
    for r in rows:
        if len(r) != len(cols):
            raise SpecError(f"table row {r!r} has {len(r)} cells for {len(cols)} columns")
    text_w = Emu(int(w / len(cols))) - 2 * TABLE_CELL_MX

    def row_h(cells, header):
        tallest = max(_text_h(str(c), 12, text_w, bold=(header or j == 0))
                      for j, c in enumerate(cells))
        return Emu(max(int(TABLE_ROW_MIN), int(tallest + 2 * TABLE_CELL_MY)))

    return [row_h(cols, True)] + [row_h(r, False) for r in rows]


def _m_table(b, w):
    h = sum(_table_row_heights(b, w))
    if b.get("takeaway"):
        h += Inches(0.3) + _text_h(b["takeaway"], 12, w - POINT_INDENT)
    return Emu(int(h))


def _r_table(s, b, x, y, w):
    cols, rows = b["columns"], b["rows"]
    heights = _table_row_heights(b, w)
    table_h = Emu(int(sum(heights)))
    shape = s.shapes.add_table(len(rows) + 1, len(cols), x, y, w, table_h)
    table = shape.table
    table.first_row = False  # style manually
    table.horz_banding = False
    for i, rh in enumerate(heights):
        table.rows[i].height = rh
    for j, name in enumerate(cols):
        cell = table.cell(0, j)
        cell.fill.solid()
        cell.fill.fore_color.rgb = INK
        _style_cell(cell, str(name), 12, WHITE, bold=True)
    for i, row in enumerate(rows):
        for j, val in enumerate(row):
            cell = table.cell(i + 1, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = WHITE if i % 2 == 0 else ROW_ALT
            _style_cell(cell, str(val), 12, INK, bold=(j == 0))
    if b.get("takeaway"):
        ty = y + table_h + Inches(0.3)
        _rect(s, x, ty + Inches(0.05), Inches(0.28), Inches(0.045), ACCENT)
        _text(s, x + POINT_INDENT, ty - Inches(0.05), w - POINT_INDENT,
              _text_h(b["takeaway"], 12, w - POINT_INDENT),
              [[(b["takeaway"], 12, INK, False)]])


def _style_cell(cell, text, size, color, bold=False):
    cell.margin_left = cell.margin_right = TABLE_CELL_MX
    cell.margin_top = cell.margin_bottom = TABLE_CELL_MY
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    para = cell.text_frame.paragraphs[0]
    run = para.add_run()
    run.text = text
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold


# Process chevrons. The point/notch depth of a chevron is ADJ × the shorter
# side, so text insets are derived from it: text never enters the notch or
# overhangs the point. The row grows (to a cap) to hold the tallest step.
PROCESS_MIN_H = Inches(1.8)
PROCESS_MAX_H = Inches(2.4)
PROCESS_ADJ = 0.28
PROCESS_GAP = Inches(0.12)
PROCESS_PAD_V = Inches(0.25)
PROCESS_PAD_H = Inches(0.14)
PROCESS_FIRST_PAD = Inches(0.3)   # flat left edge of the first (pentagon) step
PROCESS_MIN_TEXT_W = Inches(1.1)


def _process_geometry(b, w):
    """(step_w, h, cells) where cells = [(text_x_offset, text_w, text_h)]."""
    steps = b["steps"]
    _cap(steps, MAX_POINTS, "steps", "process block")
    for st in steps:
        _require(st, ["title"], "process step")
    n = len(steps)
    step_w = _cell_w(w, n, PROCESS_GAP)
    h = PROCESS_MIN_H
    for _ in range(3):  # the notch depends on h, h on the text width; converge
        notch = Emu(int(PROCESS_ADJ * min(int(step_w), int(h))))
        cells = []
        for i, st in enumerate(steps):
            left = PROCESS_FIRST_PAD if i == 0 else notch + PROCESS_PAD_H
            text_w = Emu(int(step_w - left - (notch + PROCESS_PAD_H)))
            if text_w < PROCESS_MIN_TEXT_W:
                raise SpecError(
                    f"slide {_SLIDE_NO}: a process with {n} steps in a "
                    f"{int(w) / 914400:.1f} in cell leaves {int(text_w) / 914400:.1f} in "
                    "per step for text — use fewer steps or full-width placement")
            th = _text_h(st["title"], 13, text_w, bold=True)
            bh = _text_h(st["body"], 11, text_w) if st.get("body") else Emu(0)
            cells.append((left, text_w, Emu(int(th + bh))))
        need = max(c[2] for c in cells) + 2 * PROCESS_PAD_V
        new_h = Emu(min(max(int(PROCESS_MIN_H), int(need)), int(PROCESS_MAX_H)))
        if new_h == h:
            break
        h = new_h
    if need > PROCESS_MAX_H:
        i = max(range(n), key=lambda k: cells[k][2])
        raise SpecError(
            f"slide {_SLIDE_NO}: process step {i + 1} {steps[i]['title']!r} needs "
            f"{int(need) / 914400:.1f} in of text in a {n}-step row; the shape caps "
            f"at {int(PROCESS_MAX_H) / 914400:.1f} in — cut the body to ≤ 12 words "
            "or use fewer steps")
    return step_w, h, cells


def _m_process(b, w):
    _, h, _ = _process_geometry(b, w)
    if b.get("caption"):
        h += Inches(0.3) + _text_h(b["caption"], 12, w)
    return Emu(int(h))


def _r_process(s, b, x, y, w):
    steps = b["steps"]
    shades = [INK, SECONDARY, TERTIARY]
    step_w, h, cells = _process_geometry(b, w)
    cx = x
    for i, (step, (left, text_w, _)) in enumerate(zip(steps, cells)):
        last = i == len(steps) - 1
        color = ACCENT if (last and b.get("highlight_last", True)) else shades[i % 3]
        chev = _rect(s, cx, y, step_w, h, color,
                     MSO_SHAPE.PENTAGON if i == 0 else MSO_SHAPE.CHEVRON)
        chev.adjustments[0] = PROCESS_ADJ
        paras = [[(step["title"], 13, WHITE, True)]]
        if step.get("body"):
            paras.append([(step["body"], 11, WHITE, False)])
        _text(s, cx + left, y + PROCESS_PAD_V, text_w, h - 2 * PROCESS_PAD_V,
              paras, anchor=MSO_ANCHOR.MIDDLE)
        cx += step_w + PROCESS_GAP
    if b.get("caption"):
        _text(s, x, y + h + Inches(0.3), w, _text_h(b["caption"], 12, w),
              [[(b["caption"], 12, INK, False)]])


TIMELINE_WHEN_H = Inches(0.4)


def _timeline_cells(b, w):
    ms = b["milestones"]
    _cap(ms, MAX_TIMELINE, "milestones", "timeline block")
    seg = Emu(int(w / len(ms)))
    cell_w = seg - Inches(0.25)
    text_h = Emu(0)
    for m in ms:
        _require(m, ["when", "text"], "milestone")
        _fit(str(m["when"]).upper(), 11, cell_w, TIMELINE_WHEN_H,
             f"milestone date {m['when']!r}",
             "keep 'when' short, e.g. 'Sep 2026' or 'Q1 FY27'", bold=True)
        text_h = max(text_h, _text_h(m["text"], 12, cell_w))
    return seg, cell_w, text_h


def _m_timeline(b, w):
    _, _, text_h = _timeline_cells(b, w)
    return Emu(int(Inches(0.75) + Inches(0.4) + text_h + Inches(0.1)))


def _r_timeline(s, b, x, y, w):
    ms = b["milestones"]
    seg, cell_w, text_h = _timeline_cells(b, w)
    track_y = y + Inches(0.65)
    _rect(s, x, track_y, w, Inches(0.035), HAIRLINE)
    for i, m in enumerate(ms):
        cx = x + Emu(int(seg * (i + 0.5)))
        pin = Inches(0.22)
        color = ACCENT if m.get("highlight") else INK
        _rect(s, cx - Emu(int(pin / 2)),
              track_y - Emu(int(pin / 2)) + Emu(int(Inches(0.035) / 2)),
              pin, pin, color, MSO_SHAPE.OVAL)
        cell_x = cx - Emu(int(cell_w / 2))
        _text(s, cell_x, track_y - Inches(0.62), cell_w, TIMELINE_WHEN_H,
              [[(str(m["when"]).upper(), 11, ACCENT, True)]], align=PP_ALIGN.CENTER)
        _text(s, cell_x, track_y + Inches(0.35), cell_w, text_h,
              [[(m["text"], 12, INK, False)]], align=PP_ALIGN.CENTER)


CALLOUT_PAD_X = Inches(0.4)


def _callout_parts(b, w):
    _require(b, ["body"], "callout block")
    text_w = w - 2 * CALLOUT_PAD_X
    th = _text_h(b["title"], 13, text_w, bold=True) if b.get("title") else Emu(0)
    bh = _text_h(b["body"], 12, text_w)
    return text_w, th, bh


def _m_callout(b, w):
    _, th, bh = _callout_parts(b, w)
    h = Inches(0.6) + bh  # padding
    if th:
        h += th + Inches(0.1)
    return Emu(int(h))


def _r_callout(s, b, x, y, w):
    h = _m_callout(b, w)
    text_w, th, bh = _callout_parts(b, w)
    box = _rect(s, x, y, w, h, TILE_BG, MSO_SHAPE.ROUNDED_RECTANGLE)
    box.adjustments[0] = min(0.12, 914400 * 0.1 / int(h))
    _rect(s, x, y + Inches(0.12), Inches(0.055), h - Inches(0.24), ACCENT)
    ty = y + Inches(0.3)
    if th:
        _text(s, x + CALLOUT_PAD_X, ty, text_w, th, [[(b["title"], 13, INK, True)]])
        ty += th + Inches(0.1)
    _text(s, x + CALLOUT_PAD_X, ty, text_w, bh, [[(b["body"], 12, INK, False)]])


def _m_text(b, w):
    _require(b, ["body"], "text block")
    return _text_h(b["body"], 12, w)


def _r_text(s, b, x, y, w):
    _text(s, x, y, w, _text_h(b["body"], 12, w), [[(b["body"], 12, INK, False)]])


def _m_image(b, w):
    _require(b, ["path"], "image block")
    h = Inches(float(b.get("height", 3.0)))
    if b.get("caption"):
        h += Inches(0.15) + _text_h(b["caption"], 11, w)
    if b.get("credit"):
        h += Inches(0.26)
    return Emu(int(h))


def _r_image(s, b, x, y, w):
    path = _resolve_image(b["path"])
    h = Inches(float(b.get("height", 3.0)))
    pic = s.shapes.add_picture(path, x, y, height=h)
    if pic.width > w:  # too wide for the cell: fit to width instead
        ratio = int(w) / pic.width
        pic.width = int(w)
        pic.height = int(pic.height * ratio)
        pic.top = int(y) + (int(h) - pic.height) // 2
    pic.left = int(x) + (int(w) - pic.width) // 2
    ty = y + h
    if b.get("caption"):
        ty += Inches(0.15)
        ch = _text_h(b["caption"], 11, w)
        _text(s, x, ty, w, ch, [[(b["caption"], 11, MUTED, False)]],
              align=PP_ALIGN.CENTER)
        ty += ch
    if b.get("credit"):
        _text(s, x, ty + Inches(0.04), w, Inches(0.25),
              [[(str(b["credit"]), 9, MUTED, False)]], align=PP_ALIGN.CENTER,
              content=False)


BLOCKS = {
    "columns": (_m_columns, _r_columns),
    "points": (_m_points, _r_points),
    "kpis": (_m_kpis, _r_kpis),
    "chart": (_m_chart, _r_chart),
    "table": (_m_table, _r_table),
    "process": (_m_process, _r_process),
    "timeline": (_m_timeline, _r_timeline),
    "icons": (_m_icons, _r_icons),
    "callout": (_m_callout, _r_callout),
    "text": (_m_text, _r_text),
    "image": (_m_image, _r_image),
}

_LIST_FIELD = {"columns": "items", "points": "items", "icons": "items",
               "kpis": "tiles", "process": "steps", "timeline": "milestones"}


def _block_rows(blocks):
    """Group blocks into layout rows: [b] for full-width, [left, right] pairs."""
    rows, i = [], 0
    while i < len(blocks):
        b = blocks[i]
        pl = b.get("placement", "full")
        if pl == "full":
            rows.append([b])
            i += 1
        elif pl == "left":
            if i + 1 < len(blocks) and blocks[i + 1].get("placement") == "right":
                rows.append([b, blocks[i + 1]])
                i += 2
            else:
                raise SpecError("a 'left' block must be immediately followed "
                                "by a 'right' block")
        elif pl == "right":
            raise SpecError("'right' block without a preceding 'left' block")
        else:
            raise SpecError(f"unknown placement {pl!r}; use full, left or right")
    return rows


def _row_cells(row):
    """Yield (block, x, width) for a layout row."""
    full_w = SLIDE_W - 2 * MARGIN
    if len(row) == 1:
        yield row[0], MARGIN, full_w
        return
    frac = float(row[0].get("width", 0.5))
    if not 0.35 <= frac <= 0.65:
        raise SpecError(f"left block 'width' {frac} out of range 0.35–0.65")
    left_w = Emu(int((full_w - GUTTER) * frac))
    right_w = full_w - GUTTER - left_w
    yield row[0], MARGIN, left_w
    yield row[1], MARGIN + left_w + GUTTER, right_w


def slide_content(prs, spec):
    """The general content slide: header + composable blocks on a grid."""
    _require(spec, ["title", "blocks"], "content")
    blocks = spec["blocks"]
    if len(blocks) > MAX_BLOCKS:
        raise SpecError(f"content slide has {len(blocks)} blocks; limit is "
                        f"{MAX_BLOCKS} — split the slide")
    for b in blocks:
        kind = b.get("block")
        if kind not in BLOCKS:
            raise SpecError(f"unknown block {kind!r}; valid: {sorted(BLOCKS)}")
        f = _LIST_FIELD.get(kind)
        if f:
            _require(b, [f], f"{kind} block")
    s = _blank_slide(prs)
    top = _content_header(s, spec)
    rows = _block_rows(blocks)
    heights = []
    for row in rows:
        heights.append(max(BLOCKS[b["block"]][0](b, w) for b, _, w in _row_cells(row)))
    total = sum(heights) + ROW_GAP * (len(rows) - 1)
    avail = CONTENT_BOTTOM - top
    if total > avail:
        over = (int(total) - int(avail)) / 914400
        raise SpecError(
            f"content slide {spec['title']!r} is {over:.1f}\" too tall for the "
            "canvas — trim text, reduce blocks, or split the slide")
    fill = int(total) / int(avail)
    if fill < FILL_SPARSE:
        _FIT_NOTES.append(
            f"slide {_SLIDE_NO} {spec['title']!r}: content fills {fill:.0%} of the "
            "canvas — add the visual that earns its place or merge with a "
            "neighbour, unless the emphasis is deliberate")
    # Centre the content group vertically, but keep it anchored near the
    # title — a light slide should not drift to the bottom half.
    y = top + Emu(min(int((int(avail) - int(total)) / 2), int(Inches(0.9))))
    for row, row_h in zip(rows, heights):
        for b, x, w in _row_cells(row):
            # Middle-align shorter blocks beside taller ones in the same row.
            bh = BLOCKS[b["block"]][0](b, w)
            BLOCKS[b["block"]][1](s, b, x, y + Emu(int((int(row_h) - int(bh)) / 2)), w)
        y += row_h + ROW_GAP
    _logo(s)
    return s


# ---------------------------------------------------- fixed slide types ----
def slide_title(prs, spec):
    """Title slide: full ink ground, secondary arc bottom-right, white title
    with an accent rule, subtitle and date at left, logo (if any) bottom-left.
    Title, rule, subtitle and date flow from the measured title height."""
    _require(spec, ["title"], "title")
    s = _blank_slide(prs)
    _rect(s, 0, 0, SLIDE_W, SLIDE_H, INK)
    _corner_arc(s, SECONDARY)
    x = Inches(1.1)
    title_w = SLIDE_W - Inches(2.6)
    th = _fit(spec["title"], 40, title_w, _lines_h(2, 40), "deck title",
              "shorten the deck title to fit two lines at 40 pt", bold=True)
    y = Inches(2.55)
    _text(s, x, y, title_w, th, [[(spec["title"], 40, WHITE, True)]])
    y += th + Inches(0.3)
    _rect(s, x + Inches(0.05), y, Inches(1.0), Inches(0.07), ACCENT)
    y += Inches(0.07) + Inches(0.25)
    if spec.get("subtitle"):
        sub_w = SLIDE_W - Inches(3.2)
        sh = _fit(spec["subtitle"], 18, sub_w, _lines_h(2, 18), "deck subtitle",
                  "shorten the subtitle to fit two lines at 18 pt")
        _text(s, x, y, sub_w, sh, [[(spec["subtitle"], 18, ON_DARK_SOFT, False)]])
        y += sh + Inches(0.3)
    if spec.get("date"):
        _text(s, x, y, Inches(5), Inches(0.4),
              [[(spec["date"], 12, ON_DARK_SOFT, False)]])
    _logo(s, on_dark=True)
    return s


def slide_agenda(prs, items):
    _cap(items, 6, "items", "agenda")
    s = _blank_slide(prs)
    _text(s, MARGIN, Inches(0.55), Inches(4), Inches(0.35),
          [[("TODAY", 12, ACCENT, True)]])
    _text(s, MARGIN, Inches(0.95), Inches(6), Inches(0.7),
          [[("Agenda", 28, INK, True)]])
    y = Inches(2.05)
    row_h = Inches(0.72)
    item_w = SLIDE_W - 2 * MARGIN - Inches(1.0)
    for i, item in enumerate(items):
        _fit(str(item), 14, item_w, row_h, f"agenda item {i + 1}",
             "agenda items fit two lines at 14 pt — shorten it", bold=True)
        _text(s, MARGIN, y, Inches(0.8), row_h,
              [[(f"{i + 1:02d}", 18, INK, True)]], anchor=MSO_ANCHOR.MIDDLE)
        _text(s, MARGIN + Inches(1.0), y, item_w, row_h,
              [[(str(item), 14, INK, True)]], anchor=MSO_ANCHOR.MIDDLE)
        if i < len(items) - 1:
            _hairline(s, MARGIN, y + row_h, SLIDE_W - 2 * MARGIN)
        y += row_h + Emu(9525)
    _logo(s)
    return s


def slide_section(prs, spec):
    """Section divider: white ground, slim ink spine, oversized ghost number,
    ink title. Rule and subtitle flow from the title height."""
    _require(spec, ["title"], "section")
    s = _blank_slide(prs)
    _rect(s, 0, 0, Inches(0.18), SLIDE_H, INK)
    x = Inches(1.1)
    if spec.get("number"):
        _text(s, SLIDE_W - Inches(5.1), Inches(1.35), Inches(4.1), Inches(4.0),
              [[(str(spec["number"]), 200, TILE_BG, True)]],
              align=PP_ALIGN.RIGHT, wrap=False, content=False)
        _text(s, x, Inches(2.5), Inches(4), Inches(0.4),
              [[(f"SECTION {spec['number']}", 12, ACCENT, True)]])
    title_w = SLIDE_W - Inches(3.0)
    th = _fit(spec["title"], 32, title_w, _lines_h(2, 32), "section title",
              "section titles fit two lines at 32 pt — echo the agenda wording",
              bold=True)
    y = Inches(3.0)
    _text(s, x, y, title_w, th, [[(spec["title"], 32, INK, True)]])
    y += th + Inches(0.25)
    _rect(s, x + Inches(0.05), y, Inches(0.85), Inches(0.06), ACCENT)
    y += Inches(0.06) + Inches(0.2)
    if spec.get("subtitle"):
        sub_w = SLIDE_W - Inches(3.4)
        sh = _fit(spec["subtitle"], 14, sub_w, _lines_h(2, 14), "section subtitle",
                  "shorten the subtitle to fit two lines at 14 pt")
        _text(s, x, y, sub_w, sh, [[(spec["subtitle"], 14, MUTED, False)]])
    _logo(s)
    return s


def slide_quote(prs, spec):
    _require(spec, ["text"], "quote")
    s = _blank_slide(prs)
    x = Inches(1.1)
    text_w = SLIDE_W - Inches(2.8)
    th = _fit(spec["text"], 24, text_w, _lines_h(4, 24), "quote",
              "quotes are ≤ 25 words and fit four lines at 24 pt", bold=True)
    _rect(s, x, Inches(2.3), Inches(1.0), Inches(0.07), ACCENT)
    y = Inches(2.7)
    _text(s, x, y, text_w, th, [[(spec["text"], 24, INK, True)]])
    y += th + Inches(0.3)
    if spec.get("attribution"):
        _text(s, x, y, Inches(8), Inches(0.5),
              [[(f"— {spec['attribution']}", 12, MUTED, False)]])
    _logo(s)
    return s


# -------------------------------------------------- legacy type mapping ----
def _legacy_to_content(entry):
    """Rewrite a single-purpose slide type as a one-or-two-block content slide
    so older specs keep rendering."""
    t = entry["type"]
    if t == "message":
        _require(entry, ["message"], "message")
        cols = entry.get("columns") or []
        points = entry.get("points") or []
        if cols and points:
            raise SpecError("'message' slide takes 'columns' or 'points', not both")
        if not cols and not points:
            raise SpecError("'message' slide needs 'columns' or 'points'")
        if cols:
            for col in cols:
                _require(col, ["title", "body"], "message column")
            block = {"block": "columns", "items": cols}
        else:
            block = {"block": "points", "items": points}
        return {"type": "content", "title": entry["message"],
                "kicker": entry.get("kicker"), "blocks": [block]}
    if t == "kpi":
        _require(entry, ["title", "tiles"], "kpi")
        return {"type": "content", "title": entry["title"],
                "kicker": entry.get("kicker"),
                "blocks": [{"block": "kpis", "tiles": entry["tiles"],
                            "source": entry.get("source")}]}
    if t == "chart":
        _require(entry, ["title", "chart"], "chart")
        if entry.get("takeaway"):
            ta = entry["takeaway"]
            _require(ta, ["title", "body"], "takeaway")
            blocks = [
                {"block": "chart", "chart": entry["chart"],
                 "placement": "left", "width": 0.62},
                {"block": "callout", "placement": "right",
                 "title": ta["title"], "body": ta["body"]},
            ]
        else:
            blocks = [{"block": "chart", "chart": entry["chart"]}]
        return {"type": "content", "title": entry["title"],
                "kicker": entry.get("kicker"), "blocks": blocks}
    if t == "process":
        _require(entry, ["title", "steps"], "process")
        return {"type": "content", "title": entry["title"],
                "kicker": entry.get("kicker"),
                "blocks": [{"block": "process", "steps": entry["steps"],
                            "caption": entry.get("caption"),
                            "highlight_last": entry.get("highlight_last", True)}]}
    if t == "timeline":
        _require(entry, ["title", "milestones"], "timeline")
        return {"type": "content", "title": entry["title"],
                "kicker": entry.get("kicker"),
                "blocks": [{"block": "timeline",
                            "milestones": entry["milestones"]}]}
    if t == "table":
        _require(entry, ["title", "columns", "rows"], "table")
        return {"type": "content", "title": entry["title"],
                "kicker": entry.get("kicker"),
                "blocks": [{"block": "table", "columns": entry["columns"],
                            "rows": entry["rows"],
                            "takeaway": entry.get("takeaway")}]}
    raise SpecError(f"unknown slide type {t!r}")


LEGACY_TYPES = {"message", "kpi", "chart", "process", "timeline", "table"}


# ---------------------------------------------------------------- build ----
def build(spec, out_path):
    """Render `spec` to `out_path`. Returns (slide_count, fit_notes)."""
    global _SLIDE_NO
    _FIT_NOTES.clear()
    _SLIDE_NO = 0
    if "title" not in spec:
        raise SpecError("spec needs a top-level 'title' (title slide)")
    body = spec.get("slides") or []
    if not body:
        raise SpecError("spec has no 'slides'")
    if "agenda" not in spec and len(body) >= 3:
        raise SpecError("decks with 3+ content slides need an 'agenda' list "
                        "(set \"agenda\": [] deliberately only for short decks)")
    theme_path = Path(spec["theme"]) if spec.get("theme") else DEFAULT_THEME
    if not theme_path.is_absolute():
        theme_path = SPEC_DIR / theme_path
    apply_theme(load_theme(theme_path))

    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H

    slide_title(prs, spec)
    if spec.get("agenda"):
        slide_agenda(prs, spec["agenda"])

    def render(entries):
        for entry in entries:
            kind = entry.get("type")
            if kind == "section":
                slide_section(prs, entry)
            elif kind == "quote":
                slide_quote(prs, entry)
            elif kind == "content":
                slide_content(prs, entry)
            elif kind in LEGACY_TYPES:
                slide_content(prs, _legacy_to_content(entry))
            else:
                raise SpecError(
                    f"unknown slide type {kind!r}; valid: "
                    f"{sorted({'section', 'quote', 'content'} | LEGACY_TYPES)}")

    render(body)
    appendix = spec.get("appendix") or []
    if appendix:
        slide_section(prs, {"title": "Appendix"})
        render(appendix)

    for n, slide in enumerate(prs.slides, start=1):
        if n > 1:
            _page_number(slide, n)

    prs.save(out_path)
    return len(prs.slides), list(_FIT_NOTES)


def main():
    global SPEC_DIR
    if len(sys.argv) < 2:
        sys.exit(__doc__.strip())
    if sys.argv[1] == "--icons":
        print("\n".join(_available_icons()))
        return
    spec_path = Path(sys.argv[1])
    SPEC_DIR = spec_path.resolve().parent
    spec = json.loads(spec_path.read_text())
    default_out = spec.get("output") or f"{spec.get('title', 'Deck')} — Deck v0.1.pptx"
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else spec_path.parent / default_out
    try:
        count, notes = build(spec, out_path)
    except SpecError as e:
        sys.exit(f"spec error: {e}")
    print(f"Wrote {count} slides to {out_path}")
    if notes:
        print(f"Fit report — {len(notes)} item(s) to act on:")
        for note in notes:
            print(f"  fit: {note}")
    else:
        print("Fit report: every container holds its text with room to spare.")


if __name__ == "__main__":
    main()
