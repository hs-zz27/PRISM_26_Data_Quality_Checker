"""Local Mask R-CNN person segmenter. It sees only the photo, never the annotation, rule or feedback.

Loads torchvision ``maskrcnn_resnet50_fpn_v2`` (COCO weights) from a local checkpoint; nothing is downloaded.
It runs on the CPU unless ``PRISM_EXECUTION_DEVICE=auto`` and a GPU is present (see ``core.execution_device``). Returns person outlines plus things people carry (backpack, umbrella, handbag, suitcase), which an
annotation may include, and every other object it found, by name. Pass/fail decisions belong to ``services.person_coverage``.
"""
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torchvision.models.detection import MaskRCNN_ResNet50_FPN_V2_Weights, maskrcnn_resnet50_fpn_v2
from torchvision.transforms.functional import to_tensor

from ..core.execution_device import execution_device
from ..core.person_model import CHECKPOINT_NAME, MODEL_NAME, checkpoint_path

PERSON = 1
CARRIED = {27, 28, 31, 33}  # COCO: backpack, umbrella, handbag, suitcase
CATEGORIES = MaskRCNN_ResNet50_FPN_V2_Weights.DEFAULT.meta["categories"]  # COCO names by label; nothing is downloaded
MIN_SCORE = 0.5
MASK_PROBABILITY = 0.5


class SegmenterUnavailable(RuntimeError):
    """No usable checkpoint, or the model failed. Findings become unavailable, never pass."""


@dataclass(frozen=True)
class Person:
    mask: np.ndarray  # HxW bool
    box: tuple[int, int, int, int]  # inclusive pixel extent x0, y0, x1, y1
    score: float


@dataclass(frozen=True)
class Thing:
    label: str  # COCO category name, such as "chair" or "tennis racket"
    mask: np.ndarray  # HxW bool
    score: float


@dataclass(frozen=True)
class Segmentation:
    people: list[Person]
    carried: list[np.ndarray]
    things: list[Thing] = field(default_factory=list)  # every object that is not a person, carried ones included


def extent(mask: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(mask)
    return int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())


def select_device() -> str:
    """The Torch device for the configured setting: an NVIDIA GPU, else an Apple GPU, else the CPU."""
    if execution_device() == "cpu":
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class PersonSegmenter:
    def __init__(self, path: Path, device: str | None = None):
        try:
            self.device = select_device() if device is None else device
            model = maskrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None)
            model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            self.model = model.eval().to(self.device)
        except Exception as error:  # a corrupt or wrong file, or an unusable device, fails in several ways
            raise SegmenterUnavailable(f"Cannot load {path.name}: {type(error).__name__}") from error
        self.identity = {"model": MODEL_NAME, "checkpoint_sha256": sha256(path.read_bytes()).hexdigest(),
                         "min_score": MIN_SCORE, "mask_probability": MASK_PROBABILITY, "device": self.device}

    def segment(self, image: Image.Image) -> Segmentation:
        try:
            with torch.no_grad():
                prediction = self.model([to_tensor(image.convert("RGB")).to(self.device)])[0]
        except Exception as error:
            raise SegmenterUnavailable(f"Inference failed: {type(error).__name__}") from error
        people, carried, things = [], [], []
        for label, score, soft in zip(prediction["labels"].tolist(), prediction["scores"].tolist(), prediction["masks"]):
            if score < MIN_SCORE:
                continue
            mask = soft[0].cpu().numpy() >= MASK_PROBABILITY
            if not mask.any():
                continue
            if label == PERSON:
                people.append(Person(mask=mask, box=extent(mask), score=round(float(score), 4)))
                continue
            if label in CARRIED:
                carried.append(mask)
            things.append(Thing(label=CATEGORIES[label], mask=mask, score=round(float(score), 4)))
        return Segmentation(people=people, carried=carried, things=things)


_segmenter: PersonSegmenter | None = None


def get_segmenter() -> PersonSegmenter:
    """One model per process (audit samples run in worker child processes)."""
    global _segmenter
    if _segmenter is None:
        path = checkpoint_path()
        if path is None:
            raise SegmenterUnavailable(f"No person segmenter checkpoint ({CHECKPOINT_NAME}) is installed.")
        _segmenter = PersonSegmenter(path)
    return _segmenter
