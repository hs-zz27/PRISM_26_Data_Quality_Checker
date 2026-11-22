#!/usr/bin/env python3
"""Build the review sheet for the mentor: his example photos, original outlines next to the redrawn references.

Only people kept as references in review.json are shown. Writes review_sheet/redrawn_review.pdf (via headless Chrome).

  .venv/bin/python -B evaluation/tight_reference/review_sheet.py
"""

from __future__ import annotations

from pathlib import Path
import sys

from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from evaluation.tight_reference import common  # noqa: E402
from evaluation.tight_reference.sheet_tools import CSS, GREEN, WHITE, crop, print_pdf, shapes_of, whole  # noqa: E402

OUT = HERE / "review_sheet"
LETTERS = "ABCDEFGHIJ"
APPROVED = {1236789: "the fire performer", 431398: "the bride"}
INTRO = '''<section class="first"><h1>Redrawn tight outlines for your review</h1>
<p>You said the fire performer and the bride are drawn tightly enough and the other outlines on our example sheet are not. We redrew the outlines to follow each person's visible body closely, so we can test our tool against outlines you agree are tight. The fire performer and the bride are redrawn too and marked, so you can compare them with the originals you approved.</p>
<p>Could you tell us which redrawn outlines are tight enough, and which are not? Your answer becomes the standard our tool is tested against.</p>
<p>This sheet shows your example photos with the original outline next to the redrawn one, first for the whole photo and then person by person. Only the visible part of each person is outlined; a person partly hidden behind someone is drawn in separate pieces.</p>
<p>The redrawn outlines were made with a segmentation model and checked by us one by one. People who are too small, too dark or too hidden to outline reliably are not included.</p></section>'''


def photo_section(number: int, entry: dict, review: dict, kit: Path, drawn: Path) -> str:
    """One example photo: the whole photo before and after, then each kept person before and after."""
    old, new = common.load_json(kit / entry["file"]), common.load_json(drawn / entry["file"])
    photo = Image.open(kit / entry["image"]).convert("RGB")
    refs = [cid for cid in entry["coco_annotations"] if common.is_reference(review, cid)]
    letters = {cid: LETTERS[i] for i, cid in enumerate(refs)}
    crops = ""
    for cid in refs:
        before, after = shapes_of(old, cid), shapes_of(new, cid)
        pair = [crop(photo, polygons, colour, window=before + after)
                for polygons, colour in ((before, WHITE), (after, GREEN))]
        note = f" ({APPROVED[cid]}: you already marked this one tight)" if cid in APPROVED else ""
        crops += (f'<div class="person"><h3>Person {letters[cid]}{note}</h3><div class="pair"><figure>'
                  f'<img src="{pair[0]}"><figcaption>Before: the original outline</figcaption></figure><figure>'
                  f'<img src="{pair[1]}"><figcaption>After: redrawn to follow the body</figcaption></figure></div></div>')
    before = whole(photo, {letters[cid]: shapes_of(old, cid) for cid in refs}, WHITE)
    after = whole(photo, {letters[cid]: shapes_of(new, cid) for cid in refs}, GREEN)
    return (f'<section><h2>Photo {number}</h2>\n'
            f'<div class="pair"><figure><img src="{before}"><figcaption>Before: the original outlines (white)'
            f'</figcaption></figure>\n'
            f'<figure><img src="{after}"><figcaption>After: the redrawn outlines (green)</figcaption></figure></div>\n'
            f'{crops}</section>')


def main(kit: Path = common.KIT, drawn: Path = common.DRAWN, review_path: Path = common.REVIEW):
    review = common.load_review(review_path)
    photos = [p for p in common.load_manifest(kit)["photos"] if p["category"] == "mentor_sheet"]
    sections = [photo_section(n, entry, review, kit, drawn) for n, entry in enumerate(photos, start=1)]
    html = (f'<!doctype html><html><head><meta charset="utf-8"><title>Redrawn outlines for review</title>'
            f'<style>{CSS}</style></head><body>{INTRO}{"".join(sections)}</body></html>')
    OUT.mkdir(exist_ok=True)
    page, pdf = OUT / "redrawn_review.html", OUT / "redrawn_review.pdf"
    page.write_text(html, encoding="utf-8")
    print_pdf(page, pdf)
    kept = sum(common.is_reference(review, cid) for p in photos for cid in p["coco_annotations"])
    print("people:", kept, "photos:", len(photos), "->", pdf)


if __name__ == "__main__":
    main()
