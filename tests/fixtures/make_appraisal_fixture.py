"""Generate a synthetic, non-personal appraisal-style screenshot for OCR backend tests.

Uses a large TrueType font so that real OCR engines (Apple Vision, RapidOCR) can reliably
extract the text.  The key token is "CP 1500" which parse_appraisal() extracts as cp=1500.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).parent / "appraisal_sample.png"

FONT_PATH = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_SIZE = 56
FALLBACK_SIZE = 56

LINES = [
    "CP 1500",
    "Metagross",
    "100 / 120 HP",
    "This Metagross was caught on 6/1/2026 around Sonderborg.",
]


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except (OSError, IOError):
        # Pillow >= 10 supports size arg on load_default
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()


def build() -> Image.Image:
    font = _load_font(FONT_SIZE)

    # Measure line heights so we can size the canvas properly
    dummy = Image.new("RGB", (1, 1), "white")
    dd = ImageDraw.Draw(dummy)
    widths, heights = [], []
    for line in LINES:
        bb = dd.textbbox((0, 0), line, font=font)
        widths.append(bb[2] - bb[0])
        heights.append(bb[3] - bb[1])

    padding_x = 80
    padding_y = 80
    line_gap = 30
    canvas_w = max(widths) + padding_x * 2
    canvas_h = sum(heights) + line_gap * (len(LINES) - 1) + padding_y * 2

    img = Image.new("RGB", (canvas_w, canvas_h), "white")
    d = ImageDraw.Draw(img)
    y = padding_y
    for line, h in zip(LINES, heights):
        d.text((padding_x, y), line, fill="black", font=font)
        y += h + line_gap

    return img


if __name__ == "__main__":
    img = build()
    img.save(OUT)
    print(f"wrote {OUT}  ({img.size[0]}x{img.size[1]})")
