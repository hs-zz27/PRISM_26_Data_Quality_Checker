"""How far a person's outline lies from a reference outline of the same person.

The person check compares area with a coarse model mask, which cannot tell a tight polygon from one a few
pixels loose all round: on a large person the loose band is a small share of the area. This compares the two
boundaries instead, in pixels, in both directions:

- **outward**: how far the annotation reaches beyond the person (a loose outline, or one that takes in a
  neighbour or the background);
- **inward**: how far the person reaches beyond the annotation (an outline that cuts in or leaves a part out).

Each direction is reported as the distance that 95% of the boundary stays within, the largest distance, and
the share of the boundary farther away than a tolerance. The places farther away than the tolerance are
reported as ``extra`` and ``missing`` regions in the review screen's format (see "Finding regions" in
backend/api/AUDITS.md). Boundary IoU (Cheng et al., 2021) at the same
tolerance and the plain mask IoU are reported too; the smaller of the two is the overall agreement, as the
Boundary IoU authors recommend, so that an odd shape cannot score well on either alone.

The tolerance is in pixels and should come from how far careful outlines of the same person differ, which is
measured from the mentor's examples (evaluation/tight_reference/distances.py), not from the person's height.
A person only a few tolerances tall cannot be judged this way and is marked ``too_small``.

Pure: no I/O, no model, no GPU. Nothing here decides an audit, and the reference must itself be checked
(a machine outline is a witness with its own error, not ground truth).
"""

from dataclasses import dataclass, field

import cv2
import numpy as np

from .regions import region

PERCENTILE = 95            # the boundary distance reported is the one this share of the boundary stays within
MIN_HEIGHT_TOLERANCES = 8  # a reference less than this many tolerances tall is too small to judge
MIN_REGION_TOLERANCES = 4  # a region smaller than this many tolerances squared is not reported


@dataclass(frozen=True)
class BoundaryDistance:
    tolerance_px: float
    outward_px: float          # 95% of the annotation's boundary lies within this distance of the reference
    outward_max_px: float
    outward_share: float       # share of the annotation's boundary farther than the tolerance outside the reference
    inward_px: float           # 95% of the reference's boundary lies within this distance of the annotation
    inward_max_px: float
    inward_share: float        # share of the reference's boundary farther than the tolerance outside the annotation
    mask_iou: float
    boundary_iou: float
    reference_height_px: int
    regions: list[dict] = field(default_factory=list)

    @property
    def agreement(self) -> float:
        """min(mask IoU, Boundary IoU)."""
        return min(self.mask_iou, self.boundary_iou)

    @property
    def too_small(self) -> bool:
        return self.reference_height_px < MIN_HEIGHT_TOLERANCES * self.tolerance_px


def polygons_mask(polygons, size: tuple[int, int]) -> np.ndarray:
    """One boolean mask (height x width) for all of a person's polygons; ``size`` is (width, height)."""
    mask = np.zeros((size[1], size[0]), np.uint8)
    for polygon in polygons:
        points = np.rint(np.asarray(polygon, float)).astype(np.int32)
        if len(points) >= 3:
            cv2.fillPoly(mask, [points], 1)
    return mask.astype(bool)


def _distance_to(mask: np.ndarray) -> np.ndarray:
    """Distance in pixels from every pixel to the nearest pixel of ``mask`` (0 inside it)."""
    return cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 5)


def _depth(mask: np.ndarray) -> np.ndarray:
    """Distance from every pixel of ``mask`` to the nearest pixel outside it; the photo's border counts as outside."""
    padded = np.pad(mask.astype(np.uint8), 1)
    return cv2.distanceTransform(padded, cv2.DIST_L2, 5)[1:-1, 1:-1]


def _one_side(boundary: np.ndarray, distance: np.ndarray, tolerance: float):
    values = distance[boundary]
    if not len(values):
        return 0.0, 0.0, 0.0
    return (float(np.percentile(values, PERCENTILE)), float(values.max()), float(np.mean(values > tolerance)))


def mask_iou(a: np.ndarray, b: np.ndarray) -> float:
    """Intersection over union of two boolean masks; 1.0 when both are empty."""
    union = np.count_nonzero(a | b)
    return float(np.count_nonzero(a & b) / union) if union else 1.0


def _regions(area: np.ndarray, kind: str, person_box, min_area: float, offset=(0, 0)) -> list[dict]:
    count, _, stats, _ = cv2.connectedComponentsWithStats(area.astype(np.uint8), connectivity=8)
    dx, dy = offset
    return [region(kind, [x + dx, y + dy, x + w + dx, y + h + dy], person_box, area_px=pixels)
            for x, y, w, h, pixels in stats[1:count] if pixels >= min_area]


def _window(mask: np.ndarray) -> tuple[int, int, int, int]:
    """(y0, y1, x0, x1): the mask's bounding box and one pixel more all round, kept inside the photo."""
    rows, columns = np.flatnonzero(mask.any(axis=1)), np.flatnonzero(mask.any(axis=0))
    return (max(int(rows[0]) - 1, 0), min(int(rows[-1]) + 2, mask.shape[0]),
            max(int(columns[0]) - 1, 0), min(int(columns[-1]) + 2, mask.shape[1]))


def boundary_distance(annotation: np.ndarray, reference: np.ndarray, tolerance_px: float) -> BoundaryDistance:
    """Compare an annotation mask with a reference mask of the same person (both boolean, same size)."""
    if annotation.shape != reference.shape:
        raise ValueError("The annotation and the reference must be the same size.")
    if tolerance_px <= 0:
        raise ValueError("The tolerance must be positive.")
    if not reference.any():
        raise ValueError("The reference is empty.")
    annotation, reference = annotation.astype(bool, copy=False), reference.astype(bool, copy=False)
    # Work in a window round both masks. Every distance, depth and region there equals the whole photo's: a
    # shortest path between two pixels stays in the box round them, the one-pixel margin holds the outside the
    # depths need, and where the window meets the photo's border that border still counts as outside. A small
    # person in a large photo then costs far less. An empty annotation has no window and uses the whole photo.
    y0 = x0 = 0
    if annotation.any():
        y0, y1, x0, x1 = _window(annotation | reference)
        annotation, reference = annotation[y0:y1, x0:x1], reference[y0:y1, x0:x1]
    to_reference, to_annotation = _distance_to(reference), _distance_to(annotation)
    depth_a, depth_r = _depth(annotation), _depth(reference)
    # A mask's own boundary is its pixels within one pixel of the outside; its band, those within the tolerance.
    outward = _one_side(annotation & (depth_a <= 1.0), to_reference, tolerance_px)
    inward = _one_side(reference & (depth_r <= 1.0), to_annotation, tolerance_px)
    band_a = annotation & (depth_a <= tolerance_px)
    band_r = reference & (depth_r <= tolerance_px)
    rows, columns = np.flatnonzero(reference.any(axis=1)), np.flatnonzero(reference.any(axis=0))
    person_box = [int(columns[0]) + x0, int(rows[0]) + y0, int(columns[-1]) + 1 + x0, int(rows[-1]) + 1 + y0]
    min_area = MIN_REGION_TOLERANCES * tolerance_px ** 2
    regions = (_regions(annotation & (to_reference > tolerance_px), "extra", person_box, min_area, (x0, y0))
               + _regions(reference & (to_annotation > tolerance_px), "missing", person_box, min_area, (x0, y0)))
    # Largest first; equal sizes top to bottom, then left to right, so the order never depends on how OpenCV
    # happens to number separate regions.
    regions.sort(key=lambda found: (-found["area_px"], found["box"][1], found["box"][0], found["kind"]))
    return BoundaryDistance(
        tolerance_px=float(tolerance_px),
        outward_px=outward[0], outward_max_px=outward[1], outward_share=outward[2],
        inward_px=inward[0], inward_max_px=inward[1], inward_share=inward[2],
        mask_iou=mask_iou(annotation, reference), boundary_iou=mask_iou(band_a, band_r),
        reference_height_px=int(rows[-1] - rows[0] + 1), regions=regions)


def tolerance_for(size: tuple[int, int], diagonal_fraction: float) -> float:
    """A tolerance in pixels as a share of the photo's diagonal, the way published boundary measures set it."""
    return diagonal_fraction * float(np.hypot(*size))
