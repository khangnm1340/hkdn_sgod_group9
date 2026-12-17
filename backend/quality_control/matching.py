"""One-to-one matching within ONE image. Normal input is never mutated."""

from scipy.optimize import linear_sum_assignment

from .constants import IOU_THRESHOLD
from .geometry import annotation_iou


def _assign(gts, anns, scores, allowed):
    if not gts or not anns:
        return []
    # Large bonus maximizes the NUMBER of eligible pairs first, then total IoU.
    bonus = min(len(gts), len(anns)) + 1
    weights = [
        [bonus + scores[g, a] if allowed(g, a) else 0.0 for a in anns]
        for g in gts
    ]
    rows, cols = linear_sum_assignment(weights, maximize=True)
    return [(gts[r], anns[c]) for r, c in zip(rows, cols) if weights[r][c] > 0]


def evaluate_image(image_id, ground_truth, annotations, threshold=IOU_THRESHOLD):
    """Returns counts, IoUs, OCR counts and conflicts, not a Job report."""
    # Stable ID ordering makes tie handling repeatable with the same inputs.
    gt = sorted(ground_truth, key=lambda a: str(a["id"]))
    normal = sorted(annotations, key=lambda a: str(a["id"]))
    scores = {(g, a): annotation_iou(x, y)
              for g, x in enumerate(gt) for a, y in enumerate(normal)}
    remaining_g = list(range(len(gt)))
    remaining_a = list(range(len(normal)))
    conflicts = []
    ious = []
    ocr_correct = ocr_total = 0

    def conflict(kind, g=None, a=None):
        return {
            "image_id": str(image_id),
            "type": kind,
            "ground_truth_annotation_id": str(gt[g]["id"]) if g is not None else None,
            "annotation_id": str(normal[a]["id"]) if a is not None else None,
            "iou": scores[g, a] if g is not None and a is not None else None,
        }

    def consume(pairs):
        for g, a in pairs:
            remaining_g.remove(g)
            remaining_a.remove(a)

    # Phase 1: valid object detections (same kind and sufficient overlap).
    matched = _assign(remaining_g, remaining_a, scores,
                      lambda g, a: gt[g]["kind"] == normal[a]["kind"]
                      and scores[g, a] >= threshold)
    consume(matched)
    for g, a in matched:
        ious.append(scores[g, a])
        if gt[g]["kind"] == "ocr":
            ocr_total += 1
            if gt[g]["transcription"] == normal[a]["transcription"]:
                ocr_correct += 1
            else:
                conflicts.append(conflict("mismatching_transcription", g, a))

    # Unmatched detections remain FP/FN even when paired for diagnostic purposes.
    fp, fn = len(remaining_a), len(remaining_g)

    # Phase 2: pair remaining shapes for human-readable diagnostics.
    wrong_kind = _assign(remaining_g, remaining_a, scores,
                         lambda g, a: gt[g]["kind"] != normal[a]["kind"]
                         and scores[g, a] >= threshold)
    consume(wrong_kind)
    conflicts.extend(conflict("mismatching_kind", g, a) for g, a in wrong_kind)

    low_overlap = _assign(remaining_g, remaining_a, scores,
                          lambda g, a: gt[g]["kind"] == normal[a]["kind"]
                          and 0 < scores[g, a] < threshold)
    consume(low_overlap)
    conflicts.extend(conflict("low_overlap", g, a) for g, a in low_overlap)

    conflicts.extend(conflict("missing_annotation", g=g) for g in remaining_g)
    conflicts.extend(conflict("extra_annotation", a=a) for a in remaining_a)

    return {"tp": len(matched), "fp": fp, "fn": fn, "ious": ious,
            "ocr_total": ocr_total, "ocr_correct": ocr_correct,
            "conflicts": conflicts}
