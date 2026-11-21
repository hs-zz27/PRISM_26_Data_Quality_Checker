"""Region records for the review screen ("Finding regions" in backend/api/AUDITS.md), built in one place.

Boxes here are ``[x0, y0, x1, y1]`` in zero-based image pixels, ending one past the last pixel: the
``zero_based_continuous`` convention that COCO and LabelMe coordinates already use. For ``one_based_inclusive``
data (Penn-Fudan) a check converts once, at the end: ``[x0 + 1, y0 + 1, x1, y1]``. person_coverage builds
inclusive boxes and converts them in ``_to_annotation_coordinates``; a record from this module must not go
through that conversion as well, or its end moves a pixel too far.
"""

# Where a region lies on the person, as a share of the person's height and width. These are the cut-offs
# person_coverage uses, so every check names the same patch with the same word.
TOP_SHARE, BOTTOM_SHARE = 0.2, 0.8
LEFT_SHARE, RIGHT_SHARE = 0.3, 0.7


def side_of(box, person_box) -> str:
    """``top``, ``bottom``, ``left``, ``right`` or ``middle``: where the centre of ``box`` lies on the person.

    Both boxes use the same convention; the half-pixel difference between conventions does not matter here.
    """
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    x0, y0, x1, y1 = person_box
    fy, fx = (cy - y0) / max(1, y1 - y0), (cx - x0) / max(1, x1 - x0)
    if fy < TOP_SHARE:
        return "top"
    if fy > BOTTOM_SHARE:
        return "bottom"
    if fx < LEFT_SHARE:
        return "left"
    if fx > RIGHT_SHARE:
        return "right"
    return "middle"


def region(kind: str, box, person_box, **size: int) -> dict:
    """One region record: ``kind``, ``side``, ``box`` and its size field (``area_px`` or ``length_px``)."""
    return {"kind": kind, "side": side_of(box, person_box), "box": [int(v) for v in box],
            **{name: int(value) for name, value in size.items()}}
