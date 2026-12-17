"""ONLY this adapter depends on the proposed future Ground Truth schema.

Confirm the contract with Dev Ground Truth before using it. The current ZIP does
not have Job.type, GroundTruthImage or Annotation.job. No guessing/fallback to
image_id-only annotation queries is permitted.
"""
from collections import defaultdict



class QualityNotReady(Exception):
    pass


def _annotation_payload(obj):
    return {
        "id": str(obj.id),
        "kind": obj.kind,
        "shape_type": obj.shape_type,
        "points": obj.points,
        "bbox": [obj.x1, obj.y1, obj.x2 - obj.x1, obj.y2 - obj.y1],
        "transcription": obj.transcription,
    }


def load_task_data(task_id):
    from annotations.models import Annotation
    from datasets import models as dataset_models
    from datasets.constants import JobStatus

    Job, Image = dataset_models.Job, dataset_models.Image
    GroundTruthImage = getattr(dataset_models, "GroundTruthImage", None)
    if (GroundTruthImage is None
            or "type" not in {f.name for f in Job._meta.get_fields()}
            or "job" not in {f.name for f in Annotation._meta.get_fields()}
            or not {"job", "image", "is_validated"}.issubset(
                {f.name for f in GroundTruthImage._meta.get_fields()})):
        raise QualityNotReady("Ground Truth schema is not integrated yet.")

    gt = Job.objects.filter(task_id=task_id, type="ground_truth").first()
    if gt is None or gt.status != JobStatus.COMPLETED:
        raise QualityNotReady("Complete the Ground Truth Job before calculating quality.")

    jobs = list(Job.objects.filter(task_id=task_id, type="annotation").order_by("seq"))
    job_ids = {j.id for j in jobs}
    links = list(GroundTruthImage.objects.filter(job_id=gt.id).select_related("image"))
    if not links or any(not l.is_validated for l in links):
        raise QualityNotReady("All Ground Truth images must be confirmed.")
    if any(l.image.task_id != gt.task_id or l.image.job_id not in job_ids for l in links):
        raise QualityNotReady("Ground Truth images must belong to normal Jobs in this Task.")

    image_ids = [l.image_id for l in links]
    grouped = defaultdict(list)
    for a in Annotation.objects.filter(
        task_id=task_id, image_id__in=image_ids, job_id__in=job_ids | {gt.id}
    ).order_by("id"):
        grouped[(a.job_id, a.image_id)].append(_annotation_payload(a))

    totals = defaultdict(int)
    from django.db.models import Count
    for row in Image.objects.filter(task_id=task_id, job_id__in=job_ids).values("job_id").annotate(n=Count("id")):
        totals[row["job_id"]] = row["n"]

    samples = defaultdict(list)
    for link in links:
        img = link.image
        samples[img.job_id].append({
            "image_id": str(img.id),
            "ground_truth_annotations": grouped[(gt.id, img.id)],
            "annotations": grouped[(img.job_id, img.id)],
        })

    return {
        "ground_truth_job_id": str(gt.id),
        "jobs": [{"job_id": str(j.id), "job_seq": j.seq, "job_status": j.status,
                  "total_images": totals[j.id], "samples": samples[j.id]} for j in jobs],
    }
