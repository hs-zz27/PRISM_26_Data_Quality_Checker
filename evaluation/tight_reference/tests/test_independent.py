"""A reference drawn from the person model alone, without the outline being judged (independent.py)."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

SPEC = importlib.util.spec_from_file_location("tight_reference_independent",
                                              Path(__file__).resolve().parents[1] / "independent.py")
ind = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ind)
H, W = 300, 400


def person(x0, x1, y0=40, y1=280):
    mask = np.zeros((H, W), bool)
    mask[y0:y1, x0:x1] = True
    return SimpleNamespace(mask=mask, box=(x0, y0, x1 - 1, y1 - 1), score=0.99)


class Recorder:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def predict(self, point_coords, point_labels, box, multimask_output):
        self.calls.append({"coords": point_coords, "labels": point_labels, "box": box})
        return np.stack([self.answer, ~self.answer, self.answer]), np.array([0.9, 0.95, 0.5]), None


def test_the_prompt_comes_from_the_person_model_and_the_result_stays_off_other_people():
    this, other = person(100, 180), person(170, 260)
    this.mask[:, 170:180] = False  # the model gave the shared strip to the other person
    answer = np.zeros((H, W), bool)
    answer[40:280, 95:200] = True  # the segmentation spills into the neighbour
    recorder = Recorder(answer)
    reference = ind.reference_from_detection(recorder, [this, other], 0)
    [call] = recorder.calls
    assert list(call["box"]) == [100, 40, 180, 280]  # the inclusive box, ended after its last pixel
    inside = [this.mask[int(y), int(x)] for (x, y), label in zip(call["coords"], call["labels"]) if label == 1]
    on_other = [other.mask[int(y), int(x)] for (x, y), label in zip(call["coords"], call["labels"]) if label == 0]
    assert inside and all(inside) and on_other and all(on_other)
    assert reference[150, 120] and not reference[150, 190]  # the neighbour's body is taken out
    assert not (reference & cv2.erode(other.mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)).any()


def test_a_person_in_pieces_touching_someone_or_carrying_something_goes_to_a_reviewer():
    alone = {"parts": 1, "touches_other": False, "carries": False, "model_vs_reference_iou": 0.95}
    rule = ind.GATES["in pieces, touching someone or carrying something"]
    assert not rule(alone)
    assert rule({**alone, "parts": 2}) and rule({**alone, "touches_other": True}) and rule({**alone, "carries": True})


def test_specks_are_dropped_but_a_real_separate_piece_is_kept():
    model = person(100, 180).mask
    cutout = model.copy()
    cutout[10:13, 300:303] = True      # a speck far from the person
    cutout[150:153, 185:188] = True    # a speck just beside the person
    cutout[285:299, 100:180] = True    # a large piece the person model missed, like a dress's hem
    kept = ind.drop_specks(cutout, model)
    assert kept[150, 140] and kept[290, 140]
    assert not kept[11, 301] and not kept[151, 186]


def test_touching_any_object_the_model_found_also_sends_a_person_to_a_reviewer():
    alone = {"parts": 1, "touches_other": False, "carries": False, "objects_touched": [], "model_vs_reference_iou": 0.95}
    rule = ind.GATES["in pieces, touching someone or touching any object"]
    assert not rule(alone)
    assert rule({**alone, "objects_touched": ["horse"]}) and rule({**alone, "touches_other": True})


def test_held_objects_add_negative_points_off_the_person():
    this = person(100, 180)
    racket = np.zeros((H, W), bool)
    racket[40:120, 220:300] = True
    recorder = Recorder(this.mask)
    ind.reference_from_detection(recorder, [this], 0, held=racket)
    [call] = recorder.calls
    negative = [(int(x), int(y)) for (x, y), label in zip(call["coords"], call["labels"]) if label == 0]
    assert negative and all(racket[y, x] and not this.mask[y, x] for x, y in negative)
