#!/usr/bin/env python3
"""Visual check for a rendered deck: writes PNG contact sheets of the slides.

Usage: python3 preview_deck.py <deck.pptx> [--out DIR] [--per-sheet 6] [--width 1600]

Two backends, picked automatically:

  exact      LibreOffice (`soffice` on PATH or in /Applications) converts the
             deck to PDF, and `pdftoppm` (poppler) or PyMuPDF rasterises it.
             What you see is what PowerPoint shows.
  wireframe  Built in, no extra dependencies. Re-draws every shape from the
             .pptx with Pillow and the bundled Inter metrics: fills, chevrons,
             text wrapped at the real widths, pictures, table grids; charts
             become labelled placeholders. Faithful for layout, spacing and
             text fit, which is what this check is for.

Each sheet is `<deck stem>-sheet-N.png`, slides numbered as in the deck.
Force a backend with --backend exact|wireframe.
"""

import argparse
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "assets" / "fonts"
EMU_PER_IN = 914400


# --------------------------------------------------------------- exact ----
def _soffice():
    for cand in (shutil.which("soffice"), shutil.which("libreoffice"),
                 "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if cand and Path(cand).exists():
            return cand
    return None


def render_exact(pptx, dpi=96):
    """Slides as PIL images via LibreOffice → PDF → raster. None if unavailable."""
    office = _soffice()
    if not office:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir",
                        tmp, str(pptx)], check=True, capture_output=True, timeout=180)
        pdf = Path(tmp) / (pptx.stem + ".pdf")
        if not pdf.exists():
            return None
        if shutil.which("pdftoppm"):
            subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf),
                            str(Path(tmp) / "slide")], check=True, timeout=180)
            return [Image.open(p).convert("RGB")
                    for p in sorted(Path(tmp).glob("slide*.png"))]
        try:
            import fitz  # PyMuPDF
        except ImportError:
            print("exact backend: LibreOffice found but no rasteriser "
                  "(install poppler's pdftoppm or `pip install pymupdf`); "
                  "falling back to wireframe", file=sys.stderr)
            return None
        doc = fitz.open(str(pdf))
        out = []
        for page in doc:
            pix = page.get_pixmap(dpi=dpi)
            out.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
        return out


# ----------------------------------------------------------- wireframe ----
class Wireframe:
    """Draws one slide from its python-pptx shape tree."""

    def __init__(self, prs, width_px):
        self.scale = width_px / (prs.slide_width / EMU_PER_IN)  # px per inch
        self.w = width_px
        self.h = int(prs.slide_height / EMU_PER_IN * self.scale)
        self._fonts = {}

    def px(self, emu):
        return int(emu) / EMU_PER_IN * self.scale

    def font(self, size_pt, bold):
        key = (round(size_pt * 2), bold)
        if key not in self._fonts:
            path = FONTS / ("Inter-Bold.ttf" if bold else "Inter-Regular.ttf")
            px = max(1, int(size_pt / 72 * self.scale))
            try:
                self._fonts[key] = ImageFont.truetype(str(path), px)
            except OSError:
                self._fonts[key] = ImageFont.load_default()
        return self._fonts[key]

    @staticmethod
    def rgb(color_fmt, default):
        try:
            if color_fmt.type is not None:
                c = color_fmt.rgb
                return (c[0], c[1], c[2])
        except (AttributeError, TypeError):
            pass
        return default

    def fill_color(self, shape):
        try:
            if shape.fill.type == 1:  # MSO_FILL.SOLID
                c = shape.fill.fore_color.rgb
                return (c[0], c[1], c[2])
        except (AttributeError, TypeError):
            pass
        return None

    def draw(self, slide):
        img = Image.new("RGB", (self.w, self.h), "white")
        d = ImageDraw.Draw(img)
        for shape in slide.shapes:
            x, y = self.px(shape.left), self.px(shape.top)
            w, h = self.px(shape.width), self.px(shape.height)
            box = (x, y, x + w, y + h)
            if shape.shape_type == 13:  # PICTURE
                self.picture(img, shape, box)
            elif shape.has_chart if hasattr(shape, "has_chart") else False:
                d.rectangle(box, outline=(191, 203, 218), width=2)
                d.text((x + 8, y + 8), "chart", fill=(102, 102, 102),
                       font=self.font(11, False))
            elif shape.has_table if hasattr(shape, "has_table") else False:
                self.table(d, shape, x, y)
            else:
                self.autoshape(d, shape, box)
                if shape.has_text_frame:
                    self.text_frame(d, shape.text_frame, box)
        return img

    def autoshape(self, d, shape, box):
        fill = self.fill_color(shape)
        if fill is None:
            return
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        try:
            name = shape.auto_shape_type.name if shape.auto_shape_type else "RECTANGLE"
        except (AttributeError, ValueError):
            name = "RECTANGLE"
        adj = shape.adjustments[0] if len(shape.adjustments) else 0.5
        if name in ("CHEVRON", "PENTAGON"):
            notch = adj * min(w, h)
            pts = [(x0, y0), (x1 - notch, y0), (x1, (y0 + y1) / 2),
                   (x1 - notch, y1), (x0, y1)]
            if name == "CHEVRON":
                pts.append((x0 + notch, (y0 + y1) / 2))
            d.polygon(pts, fill=fill)
        elif name == "ROUNDED_RECTANGLE":
            d.rounded_rectangle(box, radius=adj * min(w, h), fill=fill)
        elif name in ("OVAL", "TEAR"):
            d.ellipse(box, fill=fill)
        else:
            d.rectangle(box, fill=fill)

    def picture(self, img, shape, box):
        x0, y0, x1, y1 = (int(v) for v in box)
        try:
            pic = Image.open(io.BytesIO(shape.image.blob)).convert("RGBA")
            pic = pic.resize((max(1, x1 - x0), max(1, y1 - y0)))
            img.paste(pic, (x0, y0), pic)
        except Exception:
            ImageDraw.Draw(img).rectangle(box, outline=(191, 203, 218), width=2)

    def table(self, d, shape, x, y):
        tbl = shape.table
        cy = y
        for r, row in enumerate(tbl.rows):
            cx = x
            rh = self.px(row.height)
            for c, col in enumerate(tbl.columns):
                cw = self.px(col.width)
                cell = tbl.cell(r, c)
                fill = None
                try:
                    if cell.fill.type == 1:
                        col_rgb = cell.fill.fore_color.rgb
                        fill = (col_rgb[0], col_rgb[1], col_rgb[2])
                except (AttributeError, TypeError):
                    pass
                d.rectangle((cx, cy, cx + cw, cy + rh), fill=fill,
                            outline=(230, 234, 240))
                inner = (cx + self.px(cell.margin_left), cy + self.px(cell.margin_top),
                         cx + cw - self.px(cell.margin_right),
                         cy + rh - self.px(cell.margin_bottom))
                self.text_frame(d, cell.text_frame, inner,
                                anchor=cell.vertical_anchor)
                cx += cw
            cy += rh

    def text_frame(self, d, tf, box, anchor=None):
        x0, y0, x1, y1 = box
        width = x1 - x0
        lines = []  # (text, font, color, align)
        for para in tf.paragraphs:
            runs = [r for r in para.runs if r.text]
            if not runs:
                continue
            r0 = runs[0]
            size = (r0.font.size.pt if r0.font.size else 12)
            bold = bool(r0.font.bold)
            font = self.font(size, bold)
            color = self.rgb(r0.font.color, (0, 47, 108))
            text = "".join(r.text for r in runs)
            align = para.alignment
            for line in self.wrap(text, font, width, tf.word_wrap):
                lines.append((line, font, color, align, size))
        if not lines:
            return
        line_h = [f.getmetrics()[0] + f.getmetrics()[1] for _, f, _, _, _ in lines]
        total = sum(line_h)
        anchor = anchor if anchor is not None else tf.vertical_anchor
        if anchor == 3:      # MIDDLE
            y = y0 + (y1 - y0 - total) / 2
        elif anchor == 4:    # BOTTOM
            y = y1 - total
        else:
            y = y0
        for (text, font, color, align, _), lh in zip(lines, line_h):
            tw = font.getlength(text)
            if align == 2:      # CENTER
                x = x0 + (width - tw) / 2
            elif align == 3:    # RIGHT
                x = x1 - tw
            else:
                x = x0
            d.text((x, y), text, fill=color, font=font)
            y += lh

    @staticmethod
    def wrap(text, font, width, word_wrap):
        if word_wrap is False:
            return [text]
        out = []
        for para in text.split("\n"):
            words = para.split()
            cur = ""
            for word in words:
                cand = word if not cur else f"{cur} {word}"
                if font.getlength(cand) <= width:
                    cur = cand
                else:
                    if cur:
                        out.append(cur)
                    cur = word
            out.append(cur)
        return out


def render_wireframe(pptx, width_px=1280):
    from pptx import Presentation
    prs = Presentation(str(pptx))
    wf = Wireframe(prs, width_px)
    return [wf.draw(s) for s in prs.slides]


# ------------------------------------------------------------- sheets ----
def contact_sheets(images, per_sheet=6, width=1600, cols=2):
    gap = 24
    thumb_w = (width - gap * (cols + 1)) // cols
    label_h = 28
    font = ImageFont.truetype(str(FONTS / "Inter-Regular.ttf"), 16) \
        if (FONTS / "Inter-Regular.ttf").exists() else ImageFont.load_default()
    sheets = []
    for start in range(0, len(images), per_sheet):
        batch = images[start:start + per_sheet]
        rows = -(-len(batch) // cols)
        thumb_h = int(thumb_w * batch[0].height / batch[0].width)
        sheet_h = gap + rows * (thumb_h + label_h + gap)
        sheet = Image.new("RGB", (width, sheet_h), (32, 32, 32))
        d = ImageDraw.Draw(sheet)
        for i, img in enumerate(batch):
            r, c = divmod(i, cols)
            x = gap + c * (thumb_w + gap)
            y = gap + r * (thumb_h + label_h + gap)
            d.text((x, y), f"slide {start + i + 1}", fill="white", font=font)
            sheet.paste(img.resize((thumb_w, thumb_h)), (x, y + label_h))
        sheets.append(sheet)
    return sheets


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("pptx", type=Path)
    ap.add_argument("--out", type=Path, help="output directory (default: beside the deck)")
    ap.add_argument("--per-sheet", type=int, default=6)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--backend", choices=["auto", "exact", "wireframe"], default="auto")
    args = ap.parse_args()
    if not args.pptx.exists():
        sys.exit(f"not found: {args.pptx}")
    images = None
    backend = "wireframe"
    if args.backend in ("auto", "exact"):
        images = render_exact(args.pptx)
        if images:
            backend = "exact"
        elif args.backend == "exact":
            sys.exit("exact backend unavailable: install LibreOffice and poppler (pdftoppm)")
    if images is None:
        images = render_wireframe(args.pptx)
    out_dir = args.out or args.pptx.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for n, sheet in enumerate(contact_sheets(images, args.per_sheet, args.width), 1):
        p = out_dir / f"{args.pptx.stem}-sheet-{n}.png"
        sheet.save(p)
        paths.append(p)
    print(f"{backend} preview of {len(images)} slides → {len(paths)} sheet(s):")
    for p in paths:
        print(f"  {p}")


if __name__ == "__main__":
    main()
