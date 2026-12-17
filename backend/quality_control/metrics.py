"""Object-level QC metrics. Undefined ratios are represented by None (JSON null)."""


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def calculate_metrics(tp, fp, fn, ious=(), ocr_correct=0, ocr_total=0):
    ious = list(ious)
    return {
        "true_positive": tp,
        "false_positive": fp,
        "false_negative": fn,
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "accuracy": ratio(tp, tp + fp + fn),  # object-level Jaccard, not classification accuracy
        "f1_score": ratio(2 * tp, 2 * tp + fp + fn),
        "mean_iou": ratio(sum(ious), len(ious)),
        "matched_ocr_count": ocr_total,
        "correct_transcription_count": ocr_correct,
        "transcription_accuracy": ratio(ocr_correct, ocr_total),
    }
