"""Drawing and printing shared by the review sheets for the mentor (review_sheet.py, verdict_sheet.py)."""

from __future__ import annotations

import base64
from functools import lru_cache
import io
from pathlib import Path
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"  # macOS; change for other systems
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
WHITE, GREEN, SHADOW = (255, 255, 255), (40, 220, 110), (12, 12, 12)
CROP_MARGIN_PX = 12   # a person's crop reaches this far past their outline
CROP_SIZE_PX = 330    # the crop's longer side is enlarged to this ...
MAX_ZOOM = 4.0        # ... but never more than this many times
WHOLE_ZOOM = 2        # the whole photo is shown at this many times its size
CSS = """@page { size: A4; margin: 14mm; } body { font-family: Helvetica, Arial, sans-serif; font-size: 10.5pt; color: #1c1c1c; margin: 0; line-height: 1.4; }
h1 { font-size: 20pt; margin: 0 0 6pt; } h2 { font-size: 14pt; margin: 0 0 6pt; } h3 { font-size: 10.5pt; margin: 6pt 0 3pt; }
section { break-before: page; } section.first { break-before: auto; }
.pair { display: flex; gap: 4mm; } figure { margin: 0; flex: 1; } figure img { width: 100%; display: block; border: 1px solid #bbb; }
figcaption { font-size: 8.8pt; color: #555; margin-top: 2pt; } .person { break-inside: avoid; display: inline-block; width: 49%; vertical-align: top; }
.person .pair figure img { max-height: 62mm; object-fit: contain; } p { margin: 0 0 6pt; }"""


@lru_cache(maxsize=None)
def _font(size: int):
    return ImageFont.truetype(BOLD, size)


def outline(draw, points, scale, dx, dy, colour, width):
    """A closed outline with a dark edge, so it shows on light and dark photos alike."""
    line = [((x - dx) * scale, (y - dy) * scale) for x, y in points]
    draw.line(line + [line[0]], fill=SHADOW, width=width + 4, joint="curve")
    draw.line(line + [line[0]], fill=colour, width=width, joint="curve")


def uri(image) -> str:
    """The image as an inline JPEG data URI."""
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()


def label(draw, xy, text, size, bounds):
    """White text on a dark box just above ``xy``, kept inside ``bounds`` (width, height)."""
    font = _font(size)
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    x = min(max(xy[0], 2), bounds[0] - (right - left) - 10)
    y = max(xy[1] - (bottom - top) - 10, 2)
    draw.rectangle([x, y, x + right - left + 8, y + bottom - top + 8], fill=SHADOW)
    draw.text((x + 4 - left, y + 4 - top), text, font=font, fill=WHITE)


def shapes_of(document, cid) -> list:
    """The polygons of COCO annotation ``cid`` in a kit file (matched by each shape's description)."""
    return [s["points"] for s in document["shapes"] if s.get("description") == f"COCO annotation {cid}"]


def crop(photo, polygons, colour=WHITE, size: int = CROP_SIZE_PX, window=None) -> str:
    """A data URI of the photo around ``window`` (default: the polygons), enlarged, with the polygons drawn."""
    points = np.vstack([np.asarray(p) for p in (window or polygons)])
    x0, y0 = max(0, points[:, 0].min() - CROP_MARGIN_PX), max(0, points[:, 1].min() - CROP_MARGIN_PX)
    x1 = min(photo.width, points[:, 0].max() + CROP_MARGIN_PX)
    y1 = min(photo.height, points[:, 1].max() + CROP_MARGIN_PX)
    scale = min(MAX_ZOOM, size / max(x1 - x0, y1 - y0))
    image = photo.crop((int(x0), int(y0), int(x1), int(y1))).resize(
        (round((x1 - x0) * scale), round((y1 - y0) * scale)), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    for polygon in polygons:
        outline(draw, polygon, scale, int(x0), int(y0), colour, 2)
    return uri(image)


def whole(photo, labelled: dict, colour=WHITE) -> str:
    """A data URI of the photo, enlarged, with each person's outline and their label above their highest point."""
    image = photo.resize((photo.width * WHOLE_ZOOM, photo.height * WHOLE_ZOOM), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    for polygons in labelled.values():
        for polygon in polygons:
            outline(draw, polygon, WHOLE_ZOOM, 0, 0, colour, 4)
    for text, polygons in labelled.items():
        points = np.vstack([np.asarray(p) for p in polygons]) * WHOLE_ZOOM
        top = points[points[:, 1].argmin()]
        label(draw, (top[0] - 14, top[1]), str(text), 30, image.size)
    return uri(image)


def print_pdf(page: Path, pdf: Path) -> None:
    """Print an HTML page to PDF with headless Chrome."""
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                    page.as_uri()], check=True, capture_output=True, timeout=180)
