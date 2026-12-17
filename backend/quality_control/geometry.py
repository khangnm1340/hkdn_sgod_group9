"""IoU using the project's API bbox convention [x, y, width, height]."""

import math


def _rectangle(bounds):
    if len(bounds) != 4:
        raise ValueError("bbox must contain x, y, width, height")
    x, y, w, h = map(float, bounds)
    if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        raise ValueError("bbox must be finite and have positive area")
    return x, y, x + w, y + h


def rectangle_iou(a, b):
    ax1, ay1, ax2, ay2 = _rectangle(a)
    bx1, by1, bx2, by2 = _rectangle(b)
    iw = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    ih = max(0.0, min(ay2, by2) - max(ay1, by1))
    intersection = iw * ih
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - intersection
    return intersection / union


def _shape(annotation):
    from shapely.geometry import Polygon, box

    if annotation["shape_type"] == "rectangle":
        return box(*_rectangle(annotation["bbox"]))
    if annotation["shape_type"] != "polygon":
        raise ValueError("Unsupported shape")
    shape = Polygon(annotation["points"])
    if not shape.is_valid or shape.area <= 0 or not math.isfinite(shape.area):
        raise ValueError("Invalid polygon; review its annotation geometry")
    return shape


def annotation_iou(a, b):
    if a["shape_type"] == b["shape_type"] == "rectangle":
        return rectangle_iou(a["bbox"], b["bbox"])
    # Polygon-polygon or polygon-rectangle: use the actual geometry, not its bbox.
    first, second = _shape(a), _shape(b)
    return first.intersection(second).area / first.union(second).area
