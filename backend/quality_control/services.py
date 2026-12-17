"""Pure aggregation of per-image evaluation results into one normal Job report."""

from .constants import IOU_THRESHOLD
from .matching import evaluate_image
from .metrics import calculate_metrics, ratio


def evaluate_job(job_id, total_images, samples, threshold=IOU_THRESHOLD):
    samples = list(samples)
    if not 0 <= len(samples) <= total_images:
        raise ValueError("Invalid validation image count")
    if len({str(s["image_id"]) for s in samples}) != len(samples):
        raise ValueError("Duplicate validation image")

    tp = fp = fn = ocr_correct = ocr_total = 0
    ious, conflicts = [], []
    for sample in samples:
        result = evaluate_image(sample["image_id"], sample["ground_truth_annotations"],
                                sample["annotations"], threshold)
        tp += result["tp"]
        fp += result["fp"]
        fn += result["fn"]
        ocr_correct += result["ocr_correct"]
        ocr_total += result["ocr_total"]
        ious.extend(result["ious"])
        conflicts.extend(result["conflicts"])

    return {
        "job_id": str(job_id),
        "status": "evaluated" if samples else "not_evaluated",
        "total_images": total_images,
        "evaluated_images": len(samples),
        "coverage": ratio(len(samples), total_images),
        "iou_threshold": threshold,
        "metrics": calculate_metrics(tp, fp, fn, ious, ocr_correct, ocr_total),
        "conflicts": conflicts,
    }
