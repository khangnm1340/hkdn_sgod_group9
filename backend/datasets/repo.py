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
from organizations.access import assigned_filter, manager_filter
from organizations.access import manages_task as manages_task

from store.db import as_uuid, new_id, now
from store.objects import key_of, storage_ref

from .constants import Kind
from .models import Task, Job, Image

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
        "attributes": d.attributes, "organization_id": _sid(d.organization_id),
        "segment_size": d.segment_size,
        "annotation_color": d.annotation_color,
        "created_by": d.created_by_id, "created_at": d.created_at, "updated_at": d.updated_at,
        "job_seq": d.job_seq, "image_seq": d.image_seq,
    }


def image_doc(m: Image) -> dict:
    return {
        "_id": str(m.id), "task_id": str(m.task_id), "order": m.order,
        "original_filename": m.original_filename, "width": m.width, "height": m.height,
        "mime_type": m.mime_type, "size_bytes": m.size_bytes, "sha256": m.sha256,
        "storage": storage_ref(m.file_path), "job_id": _sid(m.job_id),
        "qc_status": m.qc_status, "ai_tag": m.ai_tag, "ai_reviewed_empty": m.ai_reviewed_empty,
        "uploaded_by": m.uploaded_by_id, "import_request_id": m.import_request_id, "created_at": m.created_at,
    }


def annotation_doc(a: Annotation) -> dict:
    return {
        "_id": str(a.id), "task_id": str(a.task_id), "image_id": str(a.image_id), "n": a.n,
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
        "status": j.status, "mode": j.mode, "stage": j.stage, "state": j.state,
        "assignee_id": j.assignee_id, "quantity": j.quantity, "created_by": j.created_by_id,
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
    return Annotation(
        id=doc["_id"], task_id=doc["task_id"], image_id=doc["image_id"], n=doc["n"], kind=doc["kind"],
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
                   *, attributes: dict | None = None, organization_id=None, segment_size=None,
                   annotation_color: str | None = None) -> dict:
    """Insert a task with its creator and validated attribute definitions."""
    t = now()
    with transaction.atomic():
        d = Task.objects.create(
            id=task_id or new_id(), name=name, description=description,
            attributes={} if attributes is None else attributes, organization_id=organization_id,
            segment_size=segment_size,
            annotation_color=annotation_color,
            created_by_id=owner_id, created_at=t, updated_at=t, image_seq=image_count,
        )
    return task_doc(d)


def tasks_for(user_id: int, search: str | None = None, *, organization_id=None) -> list[dict]:
    qs = Task.objects.filter(manager_filter(user_id))
    if search and search.strip():
        qs = qs.filter(name__icontains=search.strip())
    if organization_id is not None:
        qs = qs.filter(organization_id=organization_id)
    qs = qs.order_by("-created_at", "id")
    return [task_doc(d) for d in qs]


def get_task(task_id) -> dict | None:
    """The task whatever the user (background workers, admin commands)."""
    pk = as_uuid(task_id)
    d = Task.objects.filter(pk=pk).first() if pk else None
    return task_doc(d) if d else None


def task_for(user_id: int, task_id) -> dict | None:
    """Return a personal task to its creator or an organization task to a manager."""
    pk = as_uuid(task_id)
    if pk is None:
        return None
    d = Task.objects.filter(manager_filter(user_id), pk=pk).first()
    return task_doc(d) if d else None


def task_stats(task_ids: list[str]) -> dict[str, dict]:
    """Per task: image_count, total_size_bytes, unassigned_count, annotation_count, job_count."""
    stats = {d: {"image_count": 0, "total_size_bytes": 0, "unassigned_count": 0,
                 "annotation_count": 0, "job_count": 0} for d in task_ids}
    if not task_ids:
        return stats
    for row in (Image.objects.filter(task_id__in=task_ids).values("task_id")
                .annotate(n=Count("id"), size=Sum("size_bytes"), free=Count("id", filter=Q(job__isnull=True)))):
        s = stats[str(row["task_id"])]
        s["image_count"], s["total_size_bytes"], s["unassigned_count"] = row["n"], row["size"] or 0, row["free"]
    for row in Annotation.objects.filter(task_id__in=task_ids).values("task_id").annotate(n=Count("id")):
        stats[str(row["task_id"])]["annotation_count"] = row["n"]
    for row in Job.objects.filter(task_id__in=task_ids).values("task_id").annotate(n=Count("id")):
        stats[str(row["task_id"])]["job_count"] = row["n"]
    return stats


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
    """Images of a task in import order; optionally only one job's, or only unassigned ones."""
    qs = Image.objects.filter(task_id=task_id)
    if job_id is not _UNSET:
        qs = qs.filter(job_id=job_id)
    if unassigned:
        qs = qs.filter(job__isnull=True)
    qs = qs.order_by("order", "id")
    if limit:
        qs = qs[:limit]
    return [image_doc(m) for m in qs]


def get_image(image_id) -> dict | None:
    pk = as_uuid(image_id)
    m = Image.objects.filter(pk=pk).first() if pk else None
    return image_doc(m) if m else None


def image_for(user_id: int, image_id) -> tuple[dict, dict] | None:
    pk = as_uuid(image_id)
    if pk is None:
        return None
    image = Image.objects.select_related("task").filter(
        manager_filter(user_id, "task__") |
        (assigned_filter(user_id, "job__") & Q(job__task_id=F("task_id"))),
        pk=pk,
    ).first()
    return (image_doc(image), task_doc(image.task)) if image else None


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
                       *, attributes: dict | None = None) -> dict:
    """Build a document using attribute values resolved by the caller."""
    t = t or now()
    return {
        "_id": new_id(), "task_id": task_id, "image_id": image_id, "n": n, "kind": kind,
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


def insert_annotations(docs: list[dict]) -> None:
    Annotation.objects.bulk_create([_annotation_row(d) for d in docs])


def delete_annotations(image_keys) -> int:
    """Delete every annotation of these images; returns how many were removed."""
    return Annotation.objects.filter(image_id__in=list(image_keys)).delete()[0]


def annotations_for(image_keys) -> list[dict]:
    ids = list(image_keys)
    if not ids:
        return []
    qs = Annotation.objects.filter(image_id__in=ids).order_by("created_at", "n", "id")
    return [annotation_doc(a) for a in qs]


def annotation_counts(image_keys) -> dict[str, dict[str, int]]:
    ids = list(image_keys)
    out = {m: {Kind.OCR: 0, Kind.FACE: 0} for m in ids}
    if not ids:
        return out
    for row in Annotation.objects.filter(image_id__in=ids).values("image_id", "kind").annotate(n=Count("id")):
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


def visible_jobs(user_id):
    return Job.objects.select_related("task").filter(
        manager_filter(user_id, "task__") | assigned_filter(user_id),
    )


def jobs_for(user_id: int, task_id: str | None = None) -> list[tuple[dict, dict]]:
    jobs = visible_jobs(user_id)
    if task_id is not None:
        jobs = jobs.filter(task_id=task_id)
    return [(job_doc(job), task_doc(job.task)) for job in jobs.order_by("-created_at", "-seq")]


def get_job(job_id) -> dict | None:
    pk = as_uuid(job_id)
    j = Job.objects.filter(pk=pk).first() if pk else None
    return job_doc(j) if j else None


def job_for(user_id: int, job_id) -> tuple[dict, dict] | None:
    pk = as_uuid(job_id)
    job = visible_jobs(user_id).filter(pk=pk).first() if pk else None
    return (job_doc(job), task_doc(job.task)) if job else None


def update_job(job_id: str, **changes) -> None:
    Job.objects.filter(pk=job_id).update(**changes, updated_at=now())


def save_job_position(job_id, image_id, user_id: int) -> bool:
    job_pk, image_pk = as_uuid(job_id), as_uuid(image_id)
    if job_pk is None or image_pk is None:
        return False
    with transaction.atomic():
        job = visible_jobs(user_id).select_for_update(of=("self",)).filter(pk=job_pk).first()
        if job is None:
            return False
        image = Image.objects.select_for_update(of=("self",)).filter(
            pk=image_pk, job_id=job_pk, task_id=job.task_id,
        ).first()
        if image is None:
            return False
        job.last_image = image
        job.save(update_fields=["last_image"])
        return True


def job_progress(job_ids) -> dict[str, dict[str, int | None]]:
    """Count job images and resolve the resume ordinal using current ordering.

    Empty jobs have no resume ordinal. If the saved image is missing or no
    longer belongs to the job, a non-empty job resumes at ordinal zero.
    """
    out = {str(j): {"image_count": 0, "resume_ordinal": None} for j in job_ids}
    if not out:
        return out
    rows = (Image.objects.filter(job_id__in=list(out), task_id=F("job__task_id"))
            .order_by("job_id", "order", "id")
            .values_list("job_id", "id", "job__last_image_id"))
    for job_id, image_id, last_image_id in rows:
        progress = out[str(job_id)]
        ordinal = progress["image_count"]
        if ordinal == 0 or image_id == last_image_id:
            progress["resume_ordinal"] = ordinal
        progress["image_count"] += 1
    return out
