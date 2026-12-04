"""The person model also reports every other object it finds, by name (inference/person_segmenter.py)."""
import numpy as np
import torch
from PIL import Image

from backend.app.inference import person_segmenter as ps


class StandIn(torch.nn.Module):
    """Answers like Mask R-CNN: a person, a chair, an umbrella, and a chair too faint to count."""

    def forward(self, images):
        _, height, width = images[0].shape
        masks = torch.zeros((4, 1, height, width))
        masks[0, 0, 10:40, 10:20] = 0.9
        masks[1, 0, 30:50, 20:40] = 0.9
        masks[2, 0, 0:10, 30:45] = 0.9
        masks[3, 0, 40:50, 0:10] = 0.9
        return [{"labels": torch.tensor([1, 62, 28, 62]), "scores": torch.tensor([0.99, 0.8, 0.7, 0.3]),
                 "masks": masks}]


def segmenter():
    model = ps.PersonSegmenter.__new__(ps.PersonSegmenter)  # no checkpoint needed for this
    model.model, model.device = StandIn().eval(), "cpu"
    return model


def test_people_carried_things_and_every_other_object_are_reported_by_name():
    found = segmenter().segment(Image.new("RGB", (50, 50)))
    assert len(found.people) == 1 and found.people[0].box == (10, 10, 19, 39)
    assert len(found.carried) == 1 and found.carried[0][5, 35]  # the umbrella, as before
    assert [(t.label, t.score) for t in found.things] == [("chair", 0.8), ("umbrella", 0.7)]
    assert found.things[0].mask[40, 30] and not found.things[0].mask[5, 35]


def test_a_segmentation_built_without_things_still_works():
    plain = ps.Segmentation(people=[], carried=[])
    assert plain.things == []


def test_category_names_follow_the_labels_the_code_already_uses():
    assert ps.CATEGORIES[ps.PERSON] == "person"
    assert sorted(ps.CATEGORIES[i] for i in ps.CARRIED) == ["backpack", "handbag", "suitcase", "umbrella"]
