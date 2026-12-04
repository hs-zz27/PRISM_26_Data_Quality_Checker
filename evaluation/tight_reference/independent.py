#!/usr/bin/env python3
"""Check the distance measure with a reference drawn without help from the outline being judged.

  .venv/bin/python -B evaluation/tight_reference/independent.py

The references in drawn/ start from COCO's outline (its box, points inside it, a band around it), which an
audit cannot do: an outline missing a head would give a reference missing the head too. Here each person's
reference comes from the person model alone. Segment Anything is prompted with the model's box for the person,
points deep inside the model's mask and points on the other people it found, and keeps the candidate that best
matches the model's mask. The outline is used only to pick which detected person it is about, as
person_coverage does. On the mentor's five example photos, COCO's outlines are then measured against these
references and compared with his verdicts and with the checked references. Writes independent_results.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from backend.app.services import boundary_distance as bd  # noqa: E402
from evaluation.tight_reference import common, draw  # noqa: E402
from evaluation.tight_reference.compare import people  # noqa: E402
from evaluation.tight_reference.distances import sir_verdicts  # noqa: E402

CORE_FRACTION, MIN_CORE_PX = 0.03, 3  # points inside the person are taken this far inside the model's mask
BAD_REFERENCE = 0.01  # a reference farther than this share of the diagonal from the checked one is badly off
AGREEMENT_CUTS = (0.80, 0.85, 0.90)
TOUCH_FRACTION = 0.01  # an outline within this share of the diagonal of another person touches them
LOW_AGREEMENT = 0.85   # below this IoU the person model and the reference disagree (looked at after the fact)


def reference_from_detection(predictor, detected, index: int, refine: bool = False,
                             held: np.ndarray | None = None) -> np.ndarray:
    """Segment Anything's outline of detected person ``index``, prompted from the person model only.

    ``held`` marks objects the person model found that are not worn; points inside them, off the person's own
    mask, are added as "not the person" (see draw.tighten_sam).
    """
    mask = detected[index].mask
    others = np.zeros_like(mask)
    for other, person in enumerate(detected):
        if other != index:
            others |= person.mask
    height = int(mask.any(axis=1).sum())
    spacing = draw.point_spacing(height)
    core = cv2.erode(mask.astype(np.uint8), draw.disk(max(MIN_CORE_PX, int(CORE_FRACTION * height))))
    if not core.any():
        core = mask.astype(np.uint8)
    shrunk_others = cv2.erode(others.astype(np.uint8), draw.disk(draw.NEIGHBOUR_SHRINK_PX))
    neighbours = shrunk_others & (1 - mask.astype(np.uint8))
    negative = draw.interior_points(neighbours, draw.PROMPT_POINTS, spacing)
    if held is not None:
        away = held & ~(cv2.dilate(mask.astype(np.uint8), draw.disk(draw.NEIGHBOUR_SHRINK_PX)) > 0)
        negative = negative + draw.interior_points(away.astype(np.uint8), draw.PROMPT_POINTS, spacing)
    x0, y0, x1, y1 = detected[index].box  # inclusive: the prompt box ends one past the last pixel
    cutout, _ = draw.sam_cutout(predictor, np.array([x0, y0, x1 + 1, y1 + 1], float),
                                draw.interior_points(core, draw.PROMPT_POINTS, spacing), negative, mask, refine=refine)
    return drop_specks(cutout & ~(shrunk_others > 0), mask)


def drop_specks(cutout: np.ndarray, model_mask: np.ndarray) -> np.ndarray:
    """Drop pieces smaller than draw.MIN_PART_SHARE of the person: stray specks on a racket, a curb or a chair.

    Size is the only test. Requiring a piece to touch the person model's mask, as draw.py does with COCO's
    outline, drops real pieces the model misses: a dress's hem, the parts of a partly hidden person.
    """
    count, labels, stats, _ = cv2.connectedComponentsWithStats(cutout.astype(np.uint8), connectivity=8)
    least = draw.MIN_PART_SHARE * max(int(np.count_nonzero(model_mask)), 1)
    kept = [label for label in range(1, count) if stats[label, cv2.CC_STAT_AREA] >= least]
    return np.isin(labels, kept)


def run(kit: Path = common.KIT, drawn: Path = common.DRAWN, review: Path = common.REVIEW,
        refine: bool = False, avoid_held: bool = False) -> list[dict]:
    from backend.app.inference.person_segmenter import get_segmenter

    manifest = common.load_manifest(kit)
    kept = common.load_review(review)
    verdicts, _ = sir_verdicts()
    segmenter = get_segmenter()
    predictor = common.load_sam()
    rows = []
    for entry in manifest["photos"]:
        document = common.load_json(kit / entry["file"])
        checked = people(common.load_json(drawn / entry["file"]))
        image = Image.open(kit / entry["image"]).convert("RGB")
        size = image.size
        predictor.set_image(np.array(image))
        segmentation = segmenter.segment(image)
        detected, carried, things = segmentation.people, segmentation.carried, segmentation.things
        held = None
        if avoid_held:
            held = np.zeros((size[1], size[0]), bool)
            for thing in things:
                if thing.label not in draw.WORN:
                    held |= thing.mask
        everyone = {cid: bd.polygons_mask(polygons, size) for cid, polygons in people(document).items()}
        reach = draw.disk(max(1, round(TOUCH_FRACTION * float(np.hypot(*size)))))
        for cid, polygons in people(document).items():
            coco = everyone[cid]
            overlaps = [bd.mask_iou(coco, person.mask) for person in detected]
            index = int(np.argmax(overlaps)) if overlaps and max(overlaps) >= common.MIN_MATCH_IOU else None
            others = np.zeros_like(coco)
            for other, mask in everyone.items():
                if other != cid:
                    others |= mask
            for number, person in enumerate(detected):
                if number != index:
                    others |= person.mask
            near = (cv2.dilate(detected[index].mask.astype(np.uint8), reach) > 0) if index is not None else None
            row = {"file": entry["file"], "category": entry["category"], "coco_annotation": cid,
                   "mentor": verdicts.get(cid), "kept_reference": common.is_reference(kept, cid),
                   "diagonal_px": float(np.hypot(*size)), "parts": len(polygons),
                   "touches_other": bool((cv2.dilate(coco.astype(np.uint8), reach) > 0)[others].any()),
                   "carries": bool(near is not None and any((near & item).any() for item in carried)),
                   "objects_touched": sorted({thing.label for thing in things
                                              if near is not None and (near & thing.mask).any()}),
                   "matched": False}
            if index is not None:
                reference = reference_from_detection(predictor, detected, index, refine, held)
                result = bd.boundary_distance(coco, reference, 1.0)
                row.update(matched=True, outward_px=result.outward_px, inward_px=result.inward_px,
                           model_iou=round(overlaps[index], 3),
                           model_vs_reference_iou=round(bd.mask_iou(reference, detected[index].mask), 3))
                if row["kept_reference"] and cid in checked:  # how far it is from the checked reference
                    against = bd.boundary_distance(reference, bd.polygons_mask(checked[cid], size), 1.0)
                    row["reference_vs_checked_px"] = max(against.outward_px, against.inward_px)
            rows.append(row)
    return rows


def report(rows: list[dict]) -> str:
    worst = lambda r: max(r["outward_px"], r["inward_px"]) / r["diagonal_px"]  # noqa: E731
    lines = ["| Person | Mentor | Outward 95% | Inward 95% | Worse side, % of diagonal | Independent vs checked reference |",
             "|---|---|---|---|---|---|"]
    for r in sorted((r for r in rows if r["matched"] and r["mentor"]), key=worst):
        vs = f"{r['reference_vs_checked_px']:.1f} px" if "reference_vs_checked_px" in r else "no checked reference"
        lines.append(f"| {Path(r['file']).stem} / {r['coco_annotation']} | {r['mentor']} | {r['outward_px']:.1f} px | "
                     f"{r['inward_px']:.1f} px | {100 * worst(r):.2f}% | {vs} |")
    tight = [worst(r) for r in rows if r["matched"] and r["mentor"] == "tight"]
    rejected = [worst(r) for r in rows if r["matched"] and r["mentor"] == "not tight"]
    unmatched = [r["coco_annotation"] for r in rows if not r["matched"]]
    if tight and rejected:
        lines += ["", f"Tight outlines at most {100 * max(tight):.2f}% of the diagonal; rejected ones from "
                  f"{100 * min(rejected):.2f}%. {sum(x > max(tight) for x in rejected)} of {len(rejected)} rejected "
                  f"outlines lie farther than both tight ones. Not matched to a detected person: {unmatched or 'none'}."]
    checked = [r for r in rows if "reference_vs_checked_px" in r]
    bad = [r for r in checked if r["reference_vs_checked_px"] / r["diagonal_px"] > BAD_REFERENCE]
    lines += ["", f"Against the {len(checked)} checked references (all kinds of photo), the reference drawn from the "
              f"person model alone is off by more than {100 * BAD_REFERENCE:.0f}% of the diagonal for {len(bad)}.",
              "", "| Person model vs reference IoU below | Flagged | Of them badly off | Badly off not flagged |",
              "|---|---|---|---|"]
    for cut in AGREEMENT_CUTS:
        flagged = [r for r in checked if r["model_vs_reference_iou"] < cut]
        lines.append(f"| {cut:.2f} | {len(flagged)} | {sum(r in bad for r in flagged)} | "
                     f"{sum(r not in flagged for r in bad)} |")
    lines += ["", f"Rules that send a person to a reviewer instead of judging them, on the {len(checked)} checked "
              f"references ({len(bad)} badly off):", "",
              "| Send to a reviewer when | Sent | Badly off, sent | Badly off, judged anyway | Good, sent |",
              "|---|---|---|---|---|"]
    for name, rule in GATES.items():
        sent = [r for r in checked if rule(r)]
        lines.append(f"| {name} | {len(sent)} | {sum(r in bad for r in sent)} | {sum(r not in sent for r in bad)} | "
                     f"{sum(r not in bad for r in sent)} |")
    return "\n".join(lines)


GATES = {
    "drawn in more than one part": lambda r: r["parts"] > 1,
    "touches another person": lambda r: r["touches_other"],
    "model and reference disagree": lambda r: r["model_vs_reference_iou"] < LOW_AGREEMENT,
    "carries a bag, umbrella or suitcase": lambda r: r["carries"],
    "touches any object the model found": lambda r: bool(r["objects_touched"]),
    "more than one part, or touches another person": lambda r: r["parts"] > 1 or r["touches_other"],
    "in pieces, touching someone or carrying something":
        lambda r: r["parts"] > 1 or r["touches_other"] or r["carries"],
    "in pieces, touching someone or touching any object":
        lambda r: r["parts"] > 1 or r["touches_other"] or bool(r["objects_touched"]),
}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kit", type=Path, default=common.KIT)
    parser.add_argument("--drawn", type=Path, default=common.DRAWN)
    parser.add_argument("--review", type=Path, default=common.REVIEW)
    parser.add_argument("--output", type=Path, default=None,
                        help="where to write the results (default: independent_results.json beside the review file)")
    parser.add_argument("--two-pass", action="store_true",
                        help="give Segment Anything its first answer back as a hint, as draw.py does")
    parser.add_argument("--avoid-held", action="store_true",
                        help="give objects the person model finds (not worn ones) to Segment Anything as not the person")
    args = parser.parse_args()
    measured = run(args.kit, args.drawn, args.review, refine=args.two_pass, avoid_held=args.avoid_held)
    name = "_".join(["independent"] + ["two_pass"] * args.two_pass + ["avoid_held"] * args.avoid_held + ["results"]) + ".json"
    output = args.output or args.review.parent / name
    output.write_text(json.dumps(measured, indent=2) + "\n", encoding="utf-8")
    print(report(measured))
