"""Data access for tasks, images, annotations and jobs.

Storage: PostgreSQL through the Django ORM (models: datasets.models, annotations.models).
The rest of the code works with plain dicts ("documents") built by the ``*_doc``
functions below, so views and services do not depend on the ORM:

task        {_id, name, description, attributes, created_by, created_at, updated_at,
             job_seq, image_seq}
image       {_id, task_id, order, original_filename, width, height, mime_type, size_bytes,
             sha256, storage:{folder, path}, job_id, uploaded_by, import_request_id, created_at}
annotation  {_id, task_id, image_id, n, kind, shape_type, points, x1, y1, x2, y2,
             text_value, transcription, attributes, source, import_request_id,
             created_by, created_at, updated_at}
job         {_id, task_id, seq, status, quantity, last_image_id, created_by, created_at, updated_at}

Ids are UUID strings; user ids are the integer keys of the User table.
Coordinates are pixels with three decimals, origin at the top-left corner.
"""

from __future__ import annotations

import json

from django.db import transaction
from django.db.models import Count, F, Q, Sum

from annotations.models import Annotation
from store.db import as_uuid, new_id, now
from store.objects import key_of, storage_ref

from .constants import JobStatus, JobType, Kind
from .models import GroundTruthImage, Image, Job, Task

_UNSET = object()


class TaskHasImages(Exception):
    """Raised when an image-loading operation targets a non-empty task."""


def _sid(v) -> str | None:
    return None if v is None else str(v)


def r3(v) -> float:
    """Round a coordinate to three decimals (what we store and compare)."""
    return round(float(v), 3)


# ---------------------------------------------------------------- tasks


def task_doc(d: Task) -> dict:
    return {
        "_id": str(d.id), "name": d.name, "description": d.description,
        "attributes": d.attributes,
        "created_by": d.created_by_id, "created_at": d.created_at, "updated_at": d.updated_at,
        "job_seq": d.job_seq, "image_seq": d.image_seq,
    }


def image_doc(m: Image) -> dict:
    return {
        "_id": str(m.id), "task_id": str(m.task_id), "order": m.order,
        "original_filename": m.original_filename, "width": m.width, "height": m.height,
        "mime_type": m.mime_type, "size_bytes": m.size_bytes, "sha256": m.sha256,
        "storage": storage_ref(m.file_path), "job_id": _sid(m.job_id),
        "uploaded_by": m.uploaded_by_id, "import_request_id": m.import_request_id, "created_at": m.created_at,
    }


def annotation_doc(a: Annotation) -> dict:
    return {
        "_id": str(a.id), "task_id": str(a.task_id), "image_id": str(a.image_id),
        "job_id": _sid(a.job_id), "is_ground_truth": a.is_ground_truth,
        "n": a.n,
        "kind": a.kind, "x1": a.x1, "y1": a.y1, "x2": a.x2, "y2": a.y2,
        "shape_type": a.shape_type,
        "points": a.points or [[a.x1, a.y1], [a.x2, a.y2]],
        "text_value": a.transcription,
        "transcription": a.transcription,
        "attributes": a.attributes,
        "source": a.source, "import_request_id": a.import_request_id,
        "created_by": a.created_by_id,
        "created_at": a.created_at, "updated_at": a.updated_at,
    }


def job_doc(j: Job) -> dict:
    return {
        "_id": str(j.id), "task_id": str(j.task_id), "seq": j.seq,
        "job_type": j.job_type,
        "frame_selection_method": j.frame_selection_method,
        "seed": j.seed,
        "status": j.status, "quantity": j.quantity, "created_by": j.created_by_id,
        "is_validated": j.is_validated,
        "validated_at": j.validated_at,
        "validated_by": j.validated_by_id,
        "last_image_id": _sid(j.last_image_id),
        "created_at": j.created_at, "updated_at": j.updated_at,
    }


def _image_row(doc: dict) -> Image:
    return Image(
        id=doc["_id"], task_id=doc["task_id"], order=doc["order"],
        original_filename=doc["original_filename"], width=doc["width"], height=doc["height"],
        mime_type=doc["mime_type"], size_bytes=doc["size_bytes"], sha256=doc["sha256"],
        file_path=key_of(doc["storage"]), job_id=doc.get("job_id"),
        uploaded_by_id=doc["uploaded_by"], import_request_id=doc.get("import_request_id"), created_at=doc["created_at"],
    )


def _annotation_row(doc: dict) -> Annotation:
    points = doc.get("points") or [[doc["x1"], doc["y1"]], [doc["x2"], doc["y2"]]]
    is_gt = bool(doc.get("is_ground_truth", False))
    return Annotation(
        id=doc["_id"], task_id=doc["task_id"], image_id=doc["image_id"],
        job_id=doc.get("job_id") if is_gt else None,
        is_ground_truth=is_gt,
        n=doc["n"], kind=doc["kind"],
        x1=doc["x1"], y1=doc["y1"], x2=doc["x2"], y2=doc["y2"],
        shape_type=doc.get("shape_type", "rectangle"), points=points,
        transcription=doc.get("transcription"),
        attributes=doc.get("attributes", {}),
        source=doc.get("source", "manual"), import_request_id=doc.get("import_request_id"),
        created_by_id=doc.get("created_by"),
        created_at=doc["created_at"], updated_at=doc["updated_at"],
    )


# ---------------------------------------------------------------- tasks


def create_task(name: str, description: str, owner_id: int,
                   image_count: int = 0, task_id: str | None = None,
                   *, attributes: dict | None = None) -> dict:
    """Insert a task with its creator and validated attribute definitions."""
    t = now()
    with transaction.atomic():
        d = Task.objects.create(
            id=task_id or new_id(), name=name, description=description,
            attributes={} if attributes is None else attributes,
            created_by_id=owner_id, created_at=t, updated_at=t, image_seq=image_count,
        )
    return task_doc(d)


def tasks_for(user_id: int, search: str | None = None) -> list[dict]:
    qs = Task.objects.filter(created_by_id=user_id)
    if search and search.strip():
        qs = qs.filter(name__icontains=search.strip())
    qs = qs.order_by("-created_at", "id")
    return [task_doc(d) for d in qs]


def get_task(task_id) -> dict | None:
    """The task whatever the user (background workers, admin commands)."""
    pk = as_uuid(task_id)
    d = Task.objects.filter(pk=pk).first() if pk else None
    return task_doc(d) if d else None


def task_for(user_id: int, task_id) -> dict | None:
    """Return the task only to its creator."""
    pk = as_uuid(task_id)
    if pk is None:
        return None
    d = Task.objects.filter(pk=pk, created_by_id=user_id).first()
    return task_doc(d) if d else None


def task_stats(task_ids: list[str]) -> dict[str, dict]:
    """Per task: image_count, total_size_bytes, unassigned_count, annotation_count, job_count, GT status."""
    stats = {
        d: {
            "image_count": 0, "total_size_bytes": 0, "unassigned_count": 0,
            "annotation_count": 0, "job_count": 0,
            "ground_truth_job_id": None, "ground_truth_ready": False,
        }
        for d in task_ids
    }
    if not task_ids:
        return stats
    for row in (Image.objects.filter(task_id__in=task_ids).values("task_id")
                .annotate(n=Count("id"), size=Sum("size_bytes"), free=Count("id", filter=Q(job__isnull=True)))):
        s = stats[str(row["task_id"])]
        s["image_count"], s["total_size_bytes"], s["unassigned_count"] = row["n"], row["size"] or 0, row["free"]
    for row in (Annotation.objects.filter(task_id__in=task_ids, is_ground_truth=False)
                .values("task_id").annotate(n=Count("id"))):
        stats[str(row["task_id"])]["annotation_count"] = row["n"]
    for row in Job.objects.filter(task_id__in=task_ids).values("task_id").annotate(n=Count("id")):
        stats[str(row["task_id"])]["job_count"] = row["n"]
    for gt in (Job.objects.filter(task_id__in=task_ids, job_type=JobType.GROUND_TRUTH)
               .values("id", "task_id", "status", "is_validated")):
        s = stats[str(gt["task_id"])]
        s["ground_truth_job_id"] = str(gt["id"])
        s["ground_truth_ready"] = bool(gt["is_validated"] and gt["status"] == JobStatus.COMPLETED)
    return stats


def is_creator(task: dict, user_id: int) -> bool:
    return task.get("created_by") == user_id


def touch(task_id: str) -> None:
    Task.objects.filter(pk=task_id).update(updated_at=now())


def next_job_seq(task_id: str) -> int:
    """Next job number of a task (row lock, so two jobs never get the same number)."""
    with transaction.atomic():
        Task.objects.filter(pk=task_id).update(job_seq=F("job_seq") + 1, updated_at=now())
        return Task.objects.values_list("job_seq", flat=True).get(pk=task_id)


def lock_empty_task(task_id: str) -> Task:
    """Lock the task and reject image loading if it already contains images.

    Call inside an outer transaction.atomic() that also covers insertion of
    the new images. Both local upload and dataset import must use this guard.
    """
    task = Task.objects.select_for_update().get(pk=task_id)
    if Image.objects.filter(task_id=task.pk).exists():
        raise TaskHasImages("Task already contains images.")
    return task


def reserve_image_orders(task_id: str, count: int) -> int:
    """Reserve ``count`` image order numbers; returns the first one."""
    with transaction.atomic():
        Task.objects.filter(pk=task_id).update(image_seq=F("image_seq") + count, updated_at=now())
        last = Task.objects.values_list("image_seq", flat=True).get(pk=task_id)
    return last - count + 1


def delete_task(task_id: str) -> None:
    """Remove the task row; images, annotations, jobs, uploads and requests follow (CASCADE)."""
    Task.objects.filter(pk=task_id).delete()


# ---------------------------------------------------------------- image


def image_list(task_id: str, job_id=_UNSET, unassigned: bool = False, limit: int = 0) -> list[dict]:
    """Images of a task in import order; optionally only one job's (annotation or GT), or only unassigned ones."""
    qs = Image.objects.filter(task_id=task_id)
    if job_id is not _UNSET:
        if job_id is not None and Job.objects.filter(pk=job_id, job_type=JobType.GROUND_TRUTH).exists():
            qs = qs.filter(ground_truth_memberships__job_id=job_id)
        else:
            qs = qs.filter(job_id=job_id)
    if unassigned:
        qs = qs.filter(job__isnull=True)
    qs = qs.order_by("order", "id")
    if limit:
        qs = qs[:limit]
    return [image_doc(m) for m in qs]


def image_in_job(job: dict, image_id: str) -> bool:
    """Return True if ``image_id`` belongs to ``job`` (supports both annotation and GT jobs)."""
    image_pk = as_uuid(image_id)
    if image_pk is None:
        return False
    if job.get("job_type") == JobType.GROUND_TRUTH:
        return GroundTruthImage.objects.filter(
            job_id=job["_id"],
            image_id=image_pk,
            image__task_id=job["task_id"],
        ).exists()
    return Image.objects.filter(
        pk=image_pk,
        task_id=job["task_id"],
        job_id=job["_id"],
    ).exists()


def get_image(image_id) -> dict | None:
    pk = as_uuid(image_id)
    m = Image.objects.filter(pk=pk).first() if pk else None
    return image_doc(m) if m else None


def image_for(user_id: int, image_id) -> tuple[dict, dict] | None:
    """Return image only to its task creator."""
    image = get_image(image_id)
    if image is None:
        return None
    task = task_for(user_id, image["task_id"])
    if task is None:
        return None
    return image, task


def insert_image(docs: list[dict]) -> None:
    Image.objects.bulk_create([_image_row(d) for d in docs])


def delete_image(image_id: str) -> None:
    """Delete one image row; its annotations follow (CASCADE)."""
    Image.objects.filter(pk=image_id).delete()


def count_images(task_id: str, unassigned: bool = False) -> int:
    qs = Image.objects.filter(task_id=task_id)
    return qs.filter(job__isnull=True).count() if unassigned else qs.count()


# ---------------------------------------------------------------- annotations


def new_annotation_doc(task_id: str, image_id: str, n: int, kind: str, x1, y1, x2, y2,
                       transcription, user_id: int, source: str, request_id: str | None = None,
                       t=None, shape_type: str = "rectangle",
                       points: list[list[float]] | None = None,
                       *, attributes: dict | None = None,
                       is_ground_truth: bool = False,
                       job_id: str | None = None) -> dict:
    """Build a document using attribute values resolved by the caller."""
    t = t or now()
    return {
        "_id": new_id(), "task_id": task_id, "image_id": image_id,
        "job_id": job_id if is_ground_truth else None,
        "is_ground_truth": bool(is_ground_truth),
        "n": n, "kind": kind,
        "shape_type": shape_type,
        "points": points or [[r3(x1), r3(y1)], [r3(x2), r3(y2)]],
        "text_value": transcription if kind == Kind.OCR else None,
        "x1": r3(x1), "y1": r3(y1), "x2": r3(x2), "y2": r3(y2),
        "transcription": transcription if kind == Kind.OCR else None,
        "attributes": {} if attributes is None else attributes,
        "source": source,
        "import_request_id": request_id, "created_by": user_id,
        "created_at": t, "updated_at": t,
    }


def _annotation_scope_qs(image_keys, *, is_ground_truth: bool = False, job_id: str | None = None):
    qs = Annotation.objects.filter(image_id__in=list(image_keys), is_ground_truth=is_ground_truth)
    if is_ground_truth:
        if job_id is not None:
            qs = qs.filter(job_id=job_id)
    else:
        qs = qs.filter(job__isnull=True)
    return qs


def insert_annotations(docs: list[dict]) -> None:
    Annotation.objects.bulk_create([_annotation_row(d) for d in docs])


def delete_annotations(image_keys, *, is_ground_truth: bool = False, job_id: str | None = None) -> int:
    """Delete annotations of these images within one isolation scope; returns how many were removed."""
    ids = list(image_keys)
    if not ids:
        return 0
    return _annotation_scope_qs(ids, is_ground_truth=is_ground_truth, job_id=job_id).delete()[0]


def annotations_for(image_keys, *, is_ground_truth: bool = False, job_id: str | None = None) -> list[dict]:
    ids = list(image_keys)
    if not ids:
        return []
    qs = _annotation_scope_qs(ids, is_ground_truth=is_ground_truth, job_id=job_id).order_by("created_at", "n", "id")
    return [annotation_doc(a) for a in qs]


def annotation_counts(image_keys, *, is_ground_truth: bool = False, job_id: str | None = None) -> dict[str, dict[str, int]]:
    ids = list(image_keys)
    out = {m: {Kind.OCR: 0, Kind.FACE: 0} for m in ids}
    if not ids:
        return out
    qs = _annotation_scope_qs(ids, is_ground_truth=is_ground_truth, job_id=job_id)
    for row in qs.values("image_id", "kind").annotate(n=Count("id")):
        out[str(row["image_id"])][row["kind"]] = row["n"]
    return out


def annotation_key(image_id: str, a: dict) -> tuple:
    """Identity used to skip exact duplicates on "merge" imports."""
    # Stable regardless of the order of attribute keys in a JSON object.
    attribute_key = json.dumps(a.get("attributes", {}), sort_keys=True,
                               ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return (str(image_id), a["kind"], r3(a["x1"]), r3(a["y1"]), r3(a["x2"]), r3(a["y2"]),
            a.get("shape_type", "rectangle"), tuple(tuple(point) for point in a.get("points", [])),
            a.get("transcription"), attribute_key)


# ---------------------------------------------------------------- jobs


def jobs_for(user_id: int, task_id: str | None = None, job_type: str | None = None) -> list[tuple[dict, dict]]:
    """Return jobs belonging to tasks created by this user."""
    tasks = {d["_id"]: d for d in tasks_for(user_id)}
    if task_id is not None:
        tasks = {k: v for k, v in tasks.items() if k == str(task_id)}
    if not tasks:
        return []
    qs = Job.objects.filter(task_id__in=list(tasks))
    if job_type is not None:
        qs = qs.filter(job_type=job_type)
    jobs = qs.order_by("-created_at", "-seq")
    return [(job_doc(j), tasks[str(j.task_id)]) for j in jobs]


def get_job(job_id) -> dict | None:
    pk = as_uuid(job_id)
    j = Job.objects.filter(pk=pk).first() if pk else None
    return job_doc(j) if j else None


def get_ground_truth_job(task_id) -> dict | None:
    pk = as_uuid(task_id)
    j = Job.objects.filter(task_id=pk, job_type=JobType.GROUND_TRUTH).first() if pk else None
    return job_doc(j) if j else None


def job_for(user_id: int, job_id) -> tuple[dict, dict] | None:
    job = get_job(job_id)
    if job is None:
        return None
    task = task_for(user_id, job["task_id"])
    if task is None:
        return None
    return job, task


def update_job(job_id: str, **changes) -> None:
    Job.objects.filter(pk=job_id).update(**changes, updated_at=now())


def invalidate_ground_truth(job_id: str | None) -> None:
    """Clear validation state if a Ground Truth job is modified after confirmation."""
    if not job_id:
        return
    Job.objects.filter(
        pk=job_id,
        job_type=JobType.GROUND_TRUTH,
        is_validated=True,
    ).update(
        is_validated=False,
        validated_at=None,
        validated_by=None,
        status=JobStatus.IN_PROGRESS,
        updated_at=now(),
    )


def ground_truth_validation_summary(job_id: str) -> dict:
    """Return image & GT annotation counts used to evaluate Automated QC readiness."""
    gt_image_ids = list(
        GroundTruthImage.objects.filter(job_id=job_id).values_list("image_id", flat=True)
    )
    total_images = len(gt_image_ids)
    if not gt_image_ids:
        return {
            "total_images": 0,
            "annotated_images": 0,
            "unannotated_images": 0,
            "annotation_count": 0,
        }
    ann_qs = Annotation.objects.filter(
        job_id=job_id,
        is_ground_truth=True,
        image_id__in=gt_image_ids,
    )
    annotation_count = ann_qs.count()
    annotated_images = ann_qs.values("image_id").distinct().count()
    return {
        "total_images": total_images,
        "annotated_images": annotated_images,
        "unannotated_images": total_images - annotated_images,
        "annotation_count": annotation_count,
    }


def save_job_position(job_id, image_id, user_id: int) -> bool:
    """Remember an image belonging to this job and its owner's task.

    Works for both annotation jobs (Image.job) and ground truth jobs (GroundTruthImage).
    Return False for invalid IDs, an image outside the job, or denied access.
    Viewing an image does not change the annotation data or task timestamps.
    """
    job_pk, image_pk = as_uuid(job_id), as_uuid(image_id)
    if job_pk is None or image_pk is None:
        return False
    with transaction.atomic():
        job = Job.objects.filter(pk=job_pk, task__created_by_id=user_id).first()
        if job is None:
            return False
        if job.job_type == JobType.GROUND_TRUTH:
            membership = (
                GroundTruthImage.objects.select_for_update(of=("self",))
                .filter(
                    job_id=job_pk,
                    image_id=image_pk,
                    image__task_id=job.task_id,
                )
                .first()
            )
            if membership is None:
                return False
            return bool(Job.objects.filter(pk=job_pk).update(last_image_id=image_pk))

        # Lock the image so it cannot be deleted while saving the reference.
        image = (Image.objects.select_for_update(of=("self",))
                 .filter(pk=image_pk, job_id=job_pk,
                         job__task_id=F("task_id"), task__created_by_id=user_id)
                 .first())
        if image is None:
            return False
        return bool(Job.objects.filter(pk=job_pk, task_id=image.task_id,
                                       task__created_by_id=user_id)
                    .update(last_image_id=image.pk))


def job_progress(job_ids) -> dict[str, dict[str, int | None]]:
    """Count job images and resolve the resume ordinal using current ordering.

    Supports both annotation jobs (Image.job) and ground truth jobs (GroundTruthImage).
    Empty jobs have no resume ordinal. If the saved image is missing or no
    longer belongs to the job, a non-empty job resumes at ordinal zero.
    """
    out = {str(j): {"image_count": 0, "resume_ordinal": None} for j in job_ids}
    if not out:
        return out
    job_types = dict(Job.objects.filter(pk__in=list(out)).values_list("id", "job_type"))
    ann_ids = [jid for jid, jt in job_types.items() if jt != JobType.GROUND_TRUTH]
    gt_ids = [jid for jid, jt in job_types.items() if jt == JobType.GROUND_TRUTH]

    if ann_ids:
        rows = (Image.objects.filter(job_id__in=ann_ids, task_id=F("job__task_id"))
                .order_by("job_id", "order", "id")
                .values_list("job_id", "id", "job__last_image_id"))
        for job_id, image_id, last_image_id in rows:
            progress = out[str(job_id)]
            ordinal = progress["image_count"]
            if ordinal == 0 or image_id == last_image_id:
                progress["resume_ordinal"] = ordinal
            progress["image_count"] += 1

    if gt_ids:
        gt_rows = (GroundTruthImage.objects.filter(job_id__in=gt_ids, image__task_id=F("job__task_id"))
                   .order_by("job_id", "image__order", "image_id")
                   .values_list("job_id", "image_id", "job__last_image_id"))
        for job_id, image_id, last_image_id in gt_rows:
            progress = out[str(job_id)]
            ordinal = progress["image_count"]
            if ordinal == 0 or image_id == last_image_id:
                progress["resume_ordinal"] = ordinal
            progress["image_count"] += 1

    return out
