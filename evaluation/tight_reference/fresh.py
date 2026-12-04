#!/usr/bin/env python3
"""Build a held-out kit of fresh photos, to test the reviewer rule on people it has never seen.

  .venv/bin/python -B evaluation/tight_reference/fresh.py            # writes fresh/kit/
  .venv/bin/python -B evaluation/tight_reference/draw.py --kit evaluation/tight_reference/fresh/kit \\
      --output evaluation/tight_reference/fresh/drawn
  # check every drawing by eye and record it in fresh/review.json, then:
  .venv/bin/python -B evaluation/tight_reference/independent.py --kit evaluation/tight_reference/fresh/kit \\
      --drawn evaluation/tight_reference/fresh/drawn --review evaluation/tight_reference/fresh/review.json

The rule in independent.py (send anyone drawn in pieces, touching another person or carrying something to a
reviewer) was partly fitted on the first kit. This picks COCO photos the first kit did not use, with one to
three people, each at least 150 px tall and drawn in one piece: mostly people the rule would judge itself,
which is where a bad reference would do harm. The choice is seeded, so the same command picks the same photos.
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import random
import shutil
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from evaluation.tight_reference import build_kit, common  # noqa: E402

SEED = 20261204
PHOTOS = 20
MIN_HEIGHT_PX = 150
MAX_PEOPLE = 3


def choose(count: int = PHOTOS, seed: int = SEED, name: str = "fresh") -> list[tuple[dict, list[dict]]]:
    """[(image, people)]: fresh photos with one to three tall people drawn in one piece, in a seeded order."""
    used = {Path(p["image"]).stem for p in common.load_manifest()["photos"]} | set(build_kit.MENTOR_SHEET)
    for earlier in HERE.glob("fresh*/kit/kit_manifest.json"):  # never reuse a photo of a kit built before this one
        if earlier.parent.parent.name < name:
            used |= {Path(p["image"]).stem for p in common.load_json(earlier)["photos"]}
    source = common.load_json(build_kit.COCO)
    found = collections.defaultdict(list)
    for annotation in source["annotations"]:
        found[annotation["image_id"]].append(annotation)
    pool = []
    for image in sorted(source["images"], key=lambda item: item["file_name"]):
        people = sorted(found.get(image["id"], []), key=lambda a: a["id"])
        if Path(image["file_name"]).stem in used or not 1 <= len(people) <= MAX_PEOPLE:
            continue
        if any(p["iscrowd"] or not isinstance(p["segmentation"], list) or len(p["segmentation"]) != 1
               or p["bbox"][3] < MIN_HEIGHT_PX for p in people):
            continue
        if any((d / image["file_name"]).is_file() for d in build_kit.PHOTO_DIRS):
            pool.append((image, people))
    random.Random(seed).shuffle(pool)
    return pool[:count]


def build(output: Path = HERE / "fresh", count: int = PHOTOS, seed: int = SEED) -> dict:
    kit = output / "kit"
    if kit.exists():
        shutil.rmtree(kit)
    chosen = choose(count, seed, output.name)
    kit.mkdir(parents=True)
    manifest = {"seed": seed, "note": "held-out photos for testing the reviewer rule (fresh.py)", "photos": []}
    for image, people in chosen:
        stem = Path(image["file_name"]).stem
        source = next(d / image["file_name"] for d in build_kit.PHOTO_DIRS if (d / image["file_name"]).is_file())
        shutil.copyfile(source, kit / image["file_name"])
        document = build_kit.labelme.labelme_document(image, people)
        (kit / f"{stem}.json").write_bytes(build_kit.labelme.encode(document))
        category = "single" if len(people) == 1 else f"{len(people)} people"
        manifest["photos"].append({"file": f"{stem}.json", "image": image["file_name"], "category": category,
                                   "people": len(people), "shapes": len(document["shapes"]),
                                   "coco_annotations": [p["id"] for p in people]})
    manifest["people"] = sum(p["people"] for p in manifest["photos"])
    (kit / "kit_manifest.json").write_bytes(build_kit.labelme.encode(manifest))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=PHOTOS)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--output", type=Path, default=HERE / "fresh", help="a folder named fresh..., e.g. fresh2")
    args = parser.parse_args()
    built = build(args.output, args.count, args.seed)
    kinds = collections.Counter(p["category"] for p in built["photos"])
    print(f"{len(built['photos'])} photos, {built['people']} people: {dict(kinds)} -> {args.output / 'kit'}")
