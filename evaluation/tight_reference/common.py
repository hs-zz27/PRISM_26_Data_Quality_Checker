"""Loading shared by the tight-reference scripts: the kit, the review verdicts and Segment Anything."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
KIT = HERE / "kit"
DRAWN = HERE / "drawn"
REVIEW = HERE / "review.json"
SAM_CHECKPOINT = REPO / ".cache/models/sam_vit_b_01ec64.pth"
MIN_MATCH_IOU = 0.3  # an outline is about the person it overlaps most, if at least this much (as person_coverage)


def load_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_manifest(kit: Path = KIT) -> dict:
    """The kit's photo list (kit_manifest.json, written by build_kit.py)."""
    return load_json(kit / "kit_manifest.json")


def load_review(path: Path = REVIEW) -> dict:
    """{COCO annotation id as text: verdict record} from the check by eye (review.json)."""
    return load_json(path)["people"]


def is_reference(review: dict, cid) -> bool:
    """Whether a person's machine drawing was kept as a reference after the check by eye."""
    return review.get(str(cid), {}).get("verdict") == "reference"


def coco_id(shape) -> int | None:
    """The COCO annotation id a kit shape was made from ("COCO annotation 123" in its description)."""
    words = (shape.get("description") or "").split()
    return int(words[-1]) if len(words) >= 3 and words[0] == "COCO" and words[-1].isdigit() else None


def load_sam(checkpoint: Path = SAM_CHECKPOINT):
    """A Segment Anything ViT-B predictor on the CPU; stops with a clear message when the weights are missing."""
    if not Path(checkpoint).is_file():
        raise SystemExit(f"Segment Anything weights not found at {checkpoint}. See README.md, step 2.")
    from segment_anything import SamPredictor, sam_model_registry

    return SamPredictor(sam_model_registry["vit_b"](checkpoint=str(checkpoint)).eval())
