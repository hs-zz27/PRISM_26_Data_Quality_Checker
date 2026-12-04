#!/usr/bin/env python3
"""Draw tight outlines for the reference kit by machine, as a stand-in for redrawing them by hand.

For each person, Segment Anything (ViT-B weights, Apache-2.0, a 375 MB local file) cuts the person out,
prompted with COCO's box, points deep inside the person and points on neighbours. With --method grabcut,
OpenCV's GrabCut does it instead and needs no download: the inside of COCO's outline is "probably the
person", a band around it "probably background", a core where COCO's outline and the person model agree is
"certainly the person", and other people's bodies are "certainly background". Either way the visible pieces
of a partly hidden person become separate parts with one Group ID, and a result that strays too far from
COCO's person keeps COCO's outline and is listed as not redrawn.

These outlines are machine-made. They show what a tight outline looks like and are tighter than a person
would draw, so they only become a reference once the mentor has approved them (README.md).

  .venv/bin/python -B evaluation/tight_reference/draw.py          # reads kit/, writes drawn/
  .venv/bin/python -B evaluation/tight_reference/draw.py --method grabcut --output .../drawn_grabcut

Uses the application's person model file; nothing is downloaded. Photos and COCO files are not changed.
"""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import sys
from typing import NamedTuple

import cv2
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from backend.app.services.boundary_distance import mask_iou  # noqa: E402
from evaluation.tight_reference import common  # noqa: E402

BAND_FRACTION, MIN_BAND_PX = 0.06, 10      # how far outside COCO's outline the person may extend
CORE_FRACTION, MIN_CORE_PX = 0.04, 3       # how far inside COCO's outline is certainly the person
ITERATIONS = 5
MIN_PART_SHARE = 0.01                      # a visible piece smaller than this share of the person is dropped
SLIT_HOLE_SHARE = 0.004                    # a background hole larger than this share is cut open, not filled
EPSILON_PX = 1.0                           # outline simplification: points stay within this of the cut
MIN_IOU, AREA_RANGE = 0.6, (0.6, 1.3)      # safety checks against COCO's person
WINDOW_MARGIN_PX = 4                       # the crop window reaches this far past the band
NEIGHBOUR_SHRINK_PX = 2                    # other people's bodies are shrunk this much before they count
PROMPT_POINTS = 3                          # points inside the person, and on neighbours, given to Segment Anything
POINT_SPACING_FRACTION, MIN_POINT_SPACING_PX = 0.15, 10  # how far apart those points are, by person height


def raster(polygons, size) -> np.ndarray:
    mask = np.zeros((size[1], size[0]), np.uint8)
    for polygon in polygons:
        cv2.fillPoly(mask, [np.rint(np.asarray(polygon, float)).astype(np.int32)], 1)
    return mask


def disk(radius: int) -> np.ndarray:
    radius = max(int(radius), 1)
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1,) * 2)


def people(document):
    """[(shape indexes, polygons)] per person: parts sharing a group_id are one person."""
    groups = {}
    for index, shape in enumerate(document["shapes"]):
        if shape["label"] == "person":
            key = ("g", shape["group_id"]) if shape["group_id"] is not None else ("s", index)
            groups.setdefault(key, []).append(index)
    return [(indexes, [document["shapes"][i]["points"] for i in indexes]) for indexes in groups.values()]


def _skeleton(mask: np.ndarray) -> np.ndarray:
    """The middle line of every part of a mask, however thin (a morphological skeleton)."""
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    skeleton = np.zeros(mask.shape, bool)
    current = mask.astype(np.uint8)
    while current.any():
        eroded = cv2.erode(current, cross)
        skeleton |= (current > 0) & ~(cv2.dilate(eroded, cross) > 0)
        current = eroded
    return skeleton.astype(np.uint8)


def _open_holes(mask: np.ndarray, min_area: int) -> np.ndarray:
    """Fill small background holes; cut a one-pixel slit from each large hole to the outside, as annotators do.

    Small holes are filled first so a fill never plugs a slit. Each slit starts inside its hole, ends on the
    true outside (not another hole) and is a 4-connected line, so the outline tracer cannot step across it.
    """
    out = mask.copy()
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hierarchy is None:
        return out
    solid = np.zeros_like(mask)
    holes = []
    for index, contour in enumerate(contours):
        if hierarchy[0][index][3] < 0:
            cv2.drawContours(solid, [contour], -1, 1, -1)
        else:
            holes.append(contour)
    large = []
    for contour in holes:
        if cv2.contourArea(contour) < min_area:
            cv2.drawContours(out, [contour], -1, 1, -1)
        else:
            large.append(contour)
    outside_y, outside_x = np.nonzero(solid == 0)
    if not large or not len(outside_x):
        return out
    to_outside = cv2.distanceTransform(solid, cv2.DIST_L2, 3)
    for contour in large:
        region = np.zeros_like(mask)
        cv2.drawContours(region, [contour], -1, 1, -1)
        hole_y, hole_x = np.nonzero((region > 0) & (mask == 0))
        if not len(hole_x):
            continue
        first = int(np.argmin(to_outside[hole_y, hole_x]))
        start = (int(hole_x[first]), int(hole_y[first]))
        nearest = int(np.argmin((outside_x - start[0]) ** 2 + (outside_y - start[1]) ** 2))
        cv2.line(out, start, (int(outside_x[nearest]), int(outside_y[nearest])), 0, 1, lineType=cv2.LINE_4)
    return out


def _setup(photo: np.ndarray, polygons, found_mask: np.ndarray | None):
    """The crop window around COCO's person, COCO's filled outline, the band width and the certain core."""
    height_px, width_px = photo.shape[:2]
    original = raster(polygons, (width_px, height_px))
    ys, xs = np.nonzero(original)
    if not len(xs):
        return None
    person_height = ys.max() - ys.min() + 1
    band = max(MIN_BAND_PX, int(round(BAND_FRACTION * person_height)))
    core_px = max(MIN_CORE_PX, int(round(CORE_FRACTION * person_height)))
    x0, y0 = max(0, xs.min() - band - WINDOW_MARGIN_PX), max(0, ys.min() - band - WINDOW_MARGIN_PX)
    x1 = min(width_px, xs.max() + band + WINDOW_MARGIN_PX + 1)
    y1 = min(height_px, ys.max() + band + WINDOW_MARGIN_PX + 1)
    inside = original[y0:y1, x0:x1]
    core = cv2.erode(inside, disk(core_px))
    if found_mask is not None:
        found = cv2.erode(found_mask[y0:y1, x0:x1].astype(np.uint8), disk(2))
        agreed = cv2.erode(inside, disk(2)) & found
        # Shrinking erases thin limbs; their middle line, where COCO and the person model agree, stays certain.
        core = (core & found) | _skeleton(agreed)
    if not core.any():
        core = cv2.erode(inside, disk(2))
    return original, (x0, y0, x1, y1), inside, band, core


def _neighbours(others: np.ndarray, window, inside: np.ndarray) -> np.ndarray:
    """Other people's bodies in the crop ``window``, shrunk a little and kept off this person's outline."""
    x0, y0, x1, y1 = window
    return cv2.erode(others[y0:y1, x0:x1], disk(NEIGHBOUR_SHRINK_PX)) & (1 - inside)


def tighten(photo: np.ndarray, polygons, others: np.ndarray, found_mask: np.ndarray | None):
    """(list of polygons, report) by GrabCut. ``others`` marks other people's bodies; ``found_mask`` is the person model's."""
    setup = _setup(photo, polygons, found_mask)
    if setup is None:
        return None, {"reason": "empty outline"}
    original, (x0, y0, x1, y1), inside, band, core = setup
    crop = np.ascontiguousarray(photo[y0:y1, x0:x1][:, :, ::-1])  # GrabCut expects BGR
    grabcut = np.full(inside.shape, cv2.GC_BGD, np.uint8)
    grabcut[cv2.dilate(inside, disk(band)) > 0] = cv2.GC_PR_BGD
    grabcut[inside > 0] = cv2.GC_PR_FGD
    grabcut[_neighbours(others, (x0, y0, x1, y1), inside) > 0] = cv2.GC_BGD
    grabcut[core > 0] = cv2.GC_FGD
    background, foreground = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    cv2.grabCut(crop, grabcut, None, background, foreground, ITERATIONS, cv2.GC_INIT_WITH_MASK)
    person = np.isin(grabcut, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    return _finish(person, inside, core, original, (x0, y0, x1, y1))


def _finish(person: np.ndarray, inside: np.ndarray, core: np.ndarray, original: np.ndarray, window):
    """Clean a drawn person (in the crop ``window``) into outline parts, or keep COCO's when it strays."""
    x0, y0, x1, y1 = window
    person = cv2.morphologyEx(person, cv2.MORPH_OPEN, disk(1))
    person = cv2.morphologyEx(person, cv2.MORPH_CLOSE, disk(1))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(person, connectivity=8)
    keep = np.zeros_like(person)
    inside_area = inside.sum()
    for label in range(1, count):
        piece = labels == label
        if stats[label, cv2.CC_STAT_AREA] >= MIN_PART_SHARE * inside_area and (
                (piece & (core > 0)).any() or (piece & (inside > 0)).sum() >= 0.5 * piece.sum()):
            keep[piece] = 1
    keep = _open_holes(keep, int(SLIT_HOLE_SHARE * inside_area))
    full = np.zeros_like(original)
    full[y0:y1, x0:x1] = keep
    report = {"iou_with_coco": round(mask_iou(full > 0, original > 0), 3),
              "area_ratio": round(float(full.sum() / max(original.sum(), 1)), 3)}
    if report["iou_with_coco"] < MIN_IOU or not AREA_RANGE[0] <= report["area_ratio"] <= AREA_RANGE[1]:
        return None, {**report, "reason": "strayed from COCO's person"}
    contours, _ = cv2.findContours(full, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    parts = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        if cv2.contourArea(contour) < MIN_PART_SHARE * original.sum():
            continue
        simple = cv2.approxPolyDP(contour, EPSILON_PX, True).reshape(-1, 2)
        if len(simple) >= 3:
            parts.append([[float(x), float(y)] for x, y in simple])
    if not parts:
        return None, {**report, "reason": "nothing left after cleaning"}
    return parts, {**report, "parts": len(parts)}


def interior_points(mask: np.ndarray, count: int, spacing: int):
    """Up to ``count`` (x, y) points deep inside a mask, at least ``spacing`` pixels apart."""
    depth = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    points = []
    for _ in range(count):
        y, x = np.unravel_index(int(np.argmax(depth)), depth.shape)
        if depth[y, x] <= 0:
            break
        points.append((int(x), int(y)))
        cv2.circle(depth, (int(x), int(y)), int(spacing), 0, -1)
    return points


class Prompt(NamedTuple):
    """What Segment Anything is given: points inside the person, points on neighbours, and which box."""
    inside: bool
    neighbours: bool
    box: str | None  # "box" (COCO's), "wider" or None (points only, when there are points)


# Ways to prompt Segment Anything. The first draws the references; agreement.py uses the others to see how
# much the outline depends on the prompt.
PROMPTS = {
    "box, inside and neighbours": Prompt(True, True, "box"),
    "box": Prompt(False, False, "box"),
    "box and inside": Prompt(True, False, "box"),
    "wider box": Prompt(True, True, "wider"),
    "points only": Prompt(True, True, None),
}
DEFAULT_PROMPT = "box, inside and neighbours"
# With avoid_held, objects the person model finds are given to Segment Anything as "not the person", except
# these, which a person wears and which the references count as part of them.
WORN = {"backpack", "handbag", "tie", "baseball glove"}
WIDER_BOX_SHARE = 0.10                     # "wider box" widens COCO's box by this share of its size on every side


# Segment Anything is run twice: the second pass gets the first pass's answer as a hint, which removes spikes
# into gaps and detours onto neighbours. For these people, checked by eye, the second pass is worse.
ONE_PASS = {
    469408: "the second pass cuts off the catcher's mitt",
    430106: "the second pass takes in the phone held in front of her",
}


def point_spacing(person_height: int) -> int:
    return max(MIN_POINT_SPACING_PX, int(POINT_SPACING_FRACTION * person_height))


def sam_cutout(predictor, box, positive, negative, match: np.ndarray, refine: bool = True):
    """(mask, score): Segment Anything's candidate that best matches ``match``, then its own score.

    ``positive`` and ``negative`` are (x, y) photo points on the person and on neighbours; ``box`` is
    [x0, y0, x1, y1] or None. A part (just the shirt) or a merged pair matches the person less. With
    ``refine``, the chosen candidate is given back as a hint for a second pass, whose answer is returned.
    """
    coords = np.array(positive + negative, float).reshape(-1, 2)
    labels = np.array([1] * len(positive) + [0] * len(negative))
    points = {"point_coords": coords if len(coords) else None, "point_labels": labels if len(coords) else None}
    masks, scores, logits = predictor.predict(**points, box=box, multimask_output=True)
    best = max(range(len(masks)), key=lambda i: (mask_iou(masks[i], match), float(scores[i])))
    if not refine:
        return masks[best], float(scores[best])
    again, again_scores, _ = predictor.predict(**points, box=box, mask_input=logits[best][None], multimask_output=False)
    return again[0], float(again_scores[0])


def tighten_sam(predictor, photo: np.ndarray, polygons, others: np.ndarray, found_mask: np.ndarray | None,
                prompt: str = DEFAULT_PROMPT, refine: bool = True, held: np.ndarray | None = None):
    """(list of polygons, report) by Segment Anything; ``predictor`` already holds this photo.

    ``held`` marks objects the person may hold (a racket, skis, a bowl). Points deep inside them, away from the
    person model's own mask, are added as "not the person"; the objects are not cut out of the result.
    """
    if prompt not in PROMPTS:
        raise ValueError(f"Unknown prompt {prompt!r}; expected one of {tuple(PROMPTS)}.")
    use = PROMPTS[prompt]
    setup = _setup(photo, polygons, found_mask)
    if setup is None:
        return None, {"reason": "empty outline"}
    original, (x0, y0, x1, y1), inside, band, core = setup
    ys, xs = np.nonzero(original)
    spacing = point_spacing(ys.max() - ys.min() + 1)
    neighbours = _neighbours(others, (x0, y0, x1, y1), inside)
    positive = interior_points(core, PROMPT_POINTS, spacing) if use.inside else []
    negative = interior_points(neighbours, PROMPT_POINTS, spacing) if use.neighbours else []
    if held is not None and use.neighbours:
        body = found_mask[y0:y1, x0:x1] if found_mask is not None else core > 0
        away = held[y0:y1, x0:x1] & ~(cv2.dilate(body.astype(np.uint8), disk(NEIGHBOUR_SHRINK_PX)) > 0)
        negative = negative + interior_points(away.astype(np.uint8), PROMPT_POINTS, spacing)
    box = np.array([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1], float)
    if use.box == "wider":
        grow = WIDER_BOX_SHARE * np.array([box[0] - box[2], box[1] - box[3], box[2] - box[0], box[3] - box[1]])
        box = np.clip(box + grow, 0, [photo.shape[1], photo.shape[0]] * 2)
    elif use.box is None and (positive or negative):
        box = None
    def to_photo(points):  # from the crop window to the whole photo
        return [(x + x0, y + y0) for x, y in points]

    cutout, score = sam_cutout(predictor, box, to_photo(positive), to_photo(negative), original > 0, refine)
    person = cutout[y0:y1, x0:x1].astype(np.uint8)
    person &= cv2.dilate(inside, disk(band))      # never further from COCO's outline than the band
    person &= (1 - neighbours)                     # never onto another person's body
    parts, report = _finish(person, inside, core, original, (x0, y0, x1, y1))
    return parts, {**report, "sam_score": round(score, 3), "passes": 2 if refine else 1}


def draw_document(document, photo, found, predictor=None, prompt: str = DEFAULT_PROMPT, avoid_held: bool = False):
    """(redrawn document, per-person reports). ``found`` is the person model's segmentation of the photo.

    With a Segment Anything ``predictor`` (already set to this photo) people are cut out by it, else by GrabCut.
    With ``avoid_held``, objects the person model finds (other than worn ones) are given to it as not the person.
    """
    size = (document["imageWidth"], document["imageHeight"])
    everyone = people(document)
    masks = [raster(polygons, size) for _, polygons in everyone]
    matched = []
    for mask in masks:
        best, best_iou = None, common.MIN_MATCH_IOU
        for person in (found.people if found is not None else []):
            iou = mask_iou(mask > 0, person.mask)
            if iou >= best_iou:
                best, best_iou = person.mask, iou
        matched.append(best)
    held = np.zeros(photo.shape[:2], bool)
    for thing in (getattr(found, "things", []) if found is not None else []):
        if thing.label not in WORN:
            held |= thing.mask
    out = copy.deepcopy(document)
    out["shapes"] = [s for s in out["shapes"] if s["label"] != "person"]
    reports, next_group = [], max([s["group_id"] or 0 for s in document["shapes"]] + [0]) + 1
    for number, (indexes, polygons) in enumerate(everyone):
        others = np.zeros_like(masks[number])
        for other, mask in enumerate(masks):
            if other != number:
                others |= mask
                if matched[other] is not None:
                    others |= matched[other].astype(np.uint8)
        if predictor is not None:
            refine = common.coco_id(document["shapes"][indexes[0]]) not in ONE_PASS
            parts, report = tighten_sam(predictor, photo, polygons, others, matched[number], prompt, refine,
                                        held if avoid_held else None)
        else:
            parts, report = tighten(photo, polygons, others, matched[number])
        first = document["shapes"][indexes[0]]
        reports.append({"coco_annotation": first["description"], "shapes": indexes, **report,
                        "redrawn": parts is not None})
        if parts is None:
            out["shapes"] += [copy.deepcopy(document["shapes"][i]) for i in indexes]
            continue
        group = first["group_id"] if first["group_id"] is not None else (next_group if len(parts) > 1 else None)
        if group == next_group:
            next_group += 1
        for points in parts:
            out["shapes"].append({"label": "person", "points": points, "group_id": group,
                                  "description": first["description"], "shape_type": "polygon", "flags": {}})
    return out, reports


METHODS = {"grabcut": "OpenCV GrabCut seeded from COCO's outline and the person model",
           "sam": "Segment Anything ViT-B prompted with COCO's box, points inside the person and points on neighbours"}


def main(kit: Path, output: Path, method: str = "sam", checkpoint: Path = common.SAM_CHECKPOINT,
         avoid_held: bool = False):
    from backend.app.inference.person_segmenter import get_segmenter

    manifest = common.load_manifest(kit)
    segmenter = get_segmenter()
    predictor = common.load_sam(checkpoint) if method == "sam" else None
    output.mkdir(parents=True, exist_ok=True)
    log = []
    for photo_entry in manifest["photos"]:
        document = common.load_json(kit / photo_entry["file"])
        image = Image.open(kit / photo_entry["image"]).convert("RGB")
        photo = np.array(image)
        if predictor is not None:
            predictor.set_image(photo)
        redrawn, reports = draw_document(document, photo, segmenter.segment(image), predictor, avoid_held=avoid_held)
        (output / photo_entry["file"]).write_text(json.dumps(redrawn, indent=2) + "\n", encoding="utf-8")
        log.append({"file": photo_entry["file"], "category": photo_entry["category"], "people": reports})
        done = sum(r["redrawn"] for r in reports)
        print(f"{photo_entry['file']}: {done} of {len(reports)} people redrawn", flush=True)
    (output / "drawn_manifest.json").write_text(json.dumps(
        {"method": METHODS[method] + "; machine-drawn, not yet approved by the mentor", "photos": log}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kit", type=Path, default=common.KIT)
    parser.add_argument("--output", type=Path, default=common.DRAWN)
    parser.add_argument("--method", choices=sorted(METHODS), default="sam")
    parser.add_argument("--checkpoint", type=Path, default=common.SAM_CHECKPOINT)
    parser.add_argument("--avoid-held", action="store_true",
                        help="give objects the person model finds (not worn ones) to Segment Anything as not the person")
    args = parser.parse_args()
    main(args.kit, args.output, args.method, args.checkpoint, args.avoid_held)
