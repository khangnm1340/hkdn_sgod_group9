"""Data access for tasks (datasets), images (media), annotations and jobs.

Storage: PostgreSQL through the Django ORM (models: datasets.models, annotations.models).
The rest of the code works with plain dicts ("documents") built by the ``*_doc``
functions below, so views and services do not depend on the ORM:

dataset     {_id, name, description, created_by, created_at, updated_at,
             job_seq, media_seq}
media       {_id, dataset_id, order, original_filename, width, height, mime_type, size_bytes,
             sha256, storage:{folder, path}, job_id, uploaded_by, import_batch_id, created_at}
annotation  {_id, dataset_id, image_id, n, kind, x1, y1, x2, y2, transcription,
             version, source, import_batch_id,
             created_by, created_at, updated_at}
job         {_id, dataset_id, seq, assignee_id, status, quantity, created_by, created_at, updated_at}

Ids are UUID strings; user ids are the integer keys of the User table.
Coordinates are pixels with three decimals, origin at the top-left corner.
"""

from __future__ import annotations

from django.db import transaction
from django.db.models import Count, F, Q, Sum

from annotations.models import Annotation
from store.db import as_uuid, new_id, now
from store.objects import key_of, storage_ref

from .constants import Kind
from .models import Dataset, Job, Media

_UNSET = object()


def _sid(v) -> str | None:
    return None if v is None else str(v)


def r3(v) -> float:
    """Round a coordinate to three decimals (what we store and compare)."""
    return round(float(v), 3)


# ---------------------------------------------------------------- datasets


def dataset_doc(d: Dataset) -> dict:
    return {
        "_id": str(d.id), "name": d.name, "description": d.description,
        "created_by": d.created_by_id, "created_at": d.created_at, "updated_at": d.updated_at,
        "job_seq": d.job_seq, "media_seq": d.media_seq,
    }


def media_doc(m: Media) -> dict:
    return {
        "_id": str(m.id), "dataset_id": str(m.dataset_id), "order": m.order,
        "original_filename": m.original_filename, "width": m.width, "height": m.height,
        "mime_type": m.mime_type, "size_bytes": m.size_bytes, "sha256": m.sha256,
        "storage": storage_ref(m.file_path), "job_id": _sid(m.job_id),
        "uploaded_by": m.uploaded_by_id, "import_batch_id": m.import_batch_id, "created_at": m.created_at,
    }


def annotation_doc(a: Annotation) -> dict:
    return {
        "_id": str(a.id), "dataset_id": str(a.dataset_id), "image_id": str(a.image_id), "n": a.n,
        "kind": a.kind, "x1": a.x1, "y1": a.y1, "x2": a.x2, "y2": a.y2,
        "shape_type": a.shape_type,
        "points": a.points or [[a.x1, a.y1], [a.x2, a.y2]],
        "text_value": a.transcription,
        "transcription": a.transcription,
        "source": a.source, "import_batch_id": a.import_batch_id,
        "created_by": a.created_by_id,
        "created_at": a.created_at, "updated_at": a.updated_at,
    }


def job_doc(j: Job) -> dict:
    return {
        "_id": str(j.id), "dataset_id": str(j.dataset_id), "seq": j.seq, "assignee_id": j.assignee_id,
        "status": j.status, "quantity": j.quantity, "created_by": j.created_by_id,
        "created_at": j.created_at, "updated_at": j.updated_at,
    }


def _media_row(doc: dict) -> Media:
    return Media(
        id=doc["_id"], dataset_id=doc["dataset_id"], order=doc["order"],
        original_filename=doc["original_filename"], width=doc["width"], height=doc["height"],
        mime_type=doc["mime_type"], size_bytes=doc["size_bytes"], sha256=doc["sha256"],
        file_path=key_of(doc["storage"]), job_id=doc.get("job_id"),
        uploaded_by_id=doc["uploaded_by"], import_batch_id=doc.get("import_batch_id"), created_at=doc["created_at"],
    )


def _annotation_row(doc: dict) -> Annotation:
    points = doc.get("points") or [[doc["x1"], doc["y1"]], [doc["x2"], doc["y2"]]]
    return Annotation(
        id=doc["_id"], dataset_id=doc["dataset_id"], image_id=doc["image_id"], n=doc["n"], kind=doc["kind"],
        x1=doc["x1"], y1=doc["y1"], x2=doc["x2"], y2=doc["y2"],
        shape_type=doc.get("shape_type", "rectangle"), points=points,
        transcription=doc.get("transcription"),
        source=doc.get("source", "manual"), import_batch_id=doc.get("import_batch_id"),
        created_by_id=doc.get("created_by"),
        created_at=doc["created_at"], updated_at=doc["updated_at"],
    )


# ---------------------------------------------------------------- datasets


def create_dataset(name: str, description: str, owner_id: int,
                   media_count: int = 0, dataset_id: str | None = None) -> dict:
    """Insert a task with its creator; returns its document."""
    t = now()
    with transaction.atomic():
        d = Dataset.objects.create(
            id=dataset_id or new_id(), name=name, description=description,
            created_by_id=owner_id, created_at=t, updated_at=t, media_seq=media_count,
        )
    return dataset_doc(d)


def datasets_for(user_id: int, search: str | None = None) -> list[dict]:
    qs = Dataset.objects.filter(Q(created_by_id=user_id) | Q(jobs__assignee_id=user_id))
    if search and search.strip():
        qs = qs.filter(name__icontains=search.strip())
    qs = qs.order_by("-created_at", "id").distinct()
    return [dataset_doc(d) for d in qs]


def get_dataset(dataset_id) -> dict | None:
    """The task whatever the user (background workers, admin commands)."""
    pk = as_uuid(dataset_id)
    d = Dataset.objects.filter(pk=pk).first() if pk else None
    return dataset_doc(d) if d else None


def dataset_for(user_id: int, dataset_id) -> dict | None:
    """The dataset if the user created it or is assigned one of its jobs."""
    pk = as_uuid(dataset_id)
    if pk is None:
        return None
    d = Dataset.objects.filter(pk=pk).filter(Q(created_by_id=user_id) | Q(jobs__assignee_id=user_id)).first()
    return dataset_doc(d) if d else None


def dataset_stats(dataset_ids: list[str]) -> dict[str, dict]:
    """Per dataset: image_count, total_size_bytes, unassigned_count, annotation_count, job_count."""
    stats = {d: {"image_count": 0, "total_size_bytes": 0, "unassigned_count": 0,
                 "annotation_count": 0, "job_count": 0} for d in dataset_ids}
    if not dataset_ids:
        return stats
    for row in (Media.objects.filter(dataset_id__in=dataset_ids).values("dataset_id")
                .annotate(n=Count("id"), size=Sum("size_bytes"), free=Count("id", filter=Q(job__isnull=True)))):
        s = stats[str(row["dataset_id"])]
        s["image_count"], s["total_size_bytes"], s["unassigned_count"] = row["n"], row["size"] or 0, row["free"]
    for row in Annotation.objects.filter(dataset_id__in=dataset_ids).values("dataset_id").annotate(n=Count("id")):
        stats[str(row["dataset_id"])]["annotation_count"] = row["n"]
    for row in Job.objects.filter(dataset_id__in=dataset_ids).values("dataset_id").annotate(n=Count("id")):
        stats[str(row["dataset_id"])]["job_count"] = row["n"]
    return stats


def is_creator(dataset: dict, user_id: int) -> bool:
    return dataset.get("created_by") == user_id


def touch(dataset_id: str) -> None:
    Dataset.objects.filter(pk=dataset_id).update(updated_at=now())


def next_job_seq(dataset_id: str) -> int:
    """Next job number of a task (row lock, so two jobs never get the same number)."""
    with transaction.atomic():
        Dataset.objects.filter(pk=dataset_id).update(job_seq=F("job_seq") + 1, updated_at=now())
        return Dataset.objects.values_list("job_seq", flat=True).get(pk=dataset_id)


def reserve_media_orders(dataset_id: str, count: int) -> int:
    """Reserve ``count`` image order numbers; returns the first one."""
    with transaction.atomic():
        Dataset.objects.filter(pk=dataset_id).update(media_seq=F("media_seq") + count, updated_at=now())
        last = Dataset.objects.values_list("media_seq", flat=True).get(pk=dataset_id)
    return last - count + 1


def delete_dataset(dataset_id: str) -> None:
    """Remove the task row; images, annotations, jobs, batches and requests follow (CASCADE)."""
    Dataset.objects.filter(pk=dataset_id).delete()


# ---------------------------------------------------------------- media


def media_list(dataset_id: str, job_id=_UNSET, unassigned: bool = False, limit: int = 0) -> list[dict]:
    """Images of a dataset in import order; optionally only one job's, or only unassigned ones."""
    qs = Media.objects.filter(dataset_id=dataset_id)
    if job_id is not _UNSET:
        qs = qs.filter(job_id=job_id)
    if unassigned:
        qs = qs.filter(job__isnull=True)
    qs = qs.order_by("order", "id")
    if limit:
        qs = qs[:limit]
    return [media_doc(m) for m in qs]


def get_media(image_id) -> dict | None:
    pk = as_uuid(image_id)
    m = Media.objects.filter(pk=pk).first() if pk else None
    return media_doc(m) if m else None


def media_for(user_id: int, image_id) -> tuple[dict, dict] | None:
    """Return media only to its task creator or its job assignee."""
    media = get_media(image_id)
    if media is None:
        return None
    dataset = dataset_for(user_id, media["dataset_id"])
    if dataset is None:
        return None
    if not is_creator(dataset, user_id):
        job = get_job(media["job_id"]) if media.get("job_id") else None
        if job is None or job["assignee_id"] != user_id:
            return None
    return media, dataset


def insert_media(docs: list[dict]) -> None:
    Media.objects.bulk_create([_media_row(d) for d in docs])


def delete_media(image_id: str) -> None:
    """Delete one image row; its annotations follow (CASCADE)."""
    Media.objects.filter(pk=image_id).delete()


def count_media(dataset_id: str, unassigned: bool = False) -> int:
    qs = Media.objects.filter(dataset_id=dataset_id)
    return qs.filter(job__isnull=True).count() if unassigned else qs.count()


# ---------------------------------------------------------------- annotations


def new_annotation_doc(dataset_id: str, image_id: str, n: int, kind: str, x1, y1, x2, y2,
                       transcription, user_id: int, source: str, batch_id: str | None = None,
                       t=None, shape_type: str = "rectangle",
                       points: list[list[float]] | None = None) -> dict:
    t = t or now()
    return {
        "_id": new_id(), "dataset_id": dataset_id, "image_id": image_id, "n": n, "kind": kind,
        "shape_type": shape_type,
        "points": points or [[r3(x1), r3(y1)], [r3(x2), r3(y2)]],
        "text_value": transcription if kind == Kind.OCR else None,
        "x1": r3(x1), "y1": r3(y1), "x2": r3(x2), "y2": r3(y2),
        "transcription": transcription if kind == Kind.OCR else None,
        "source": source,
        "import_batch_id": batch_id, "created_by": user_id,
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
    return (str(image_id), a["kind"], r3(a["x1"]), r3(a["y1"]), r3(a["x2"]), r3(a["y2"]),
            a.get("shape_type", "rectangle"), tuple(tuple(point) for point in a.get("points", [])),
            a.get("transcription"))


# ---------------------------------------------------------------- jobs


def jobs_for(user_id: int, dataset_id: str | None = None) -> list[tuple[dict, dict]]:
    """Creator sees every job; an assignee sees only their own jobs."""
    datasets = {d["_id"]: d for d in datasets_for(user_id)}
    if dataset_id is not None:
        datasets = {k: v for k, v in datasets.items() if k == str(dataset_id)}
    if not datasets:
        return []
    jobs = Job.objects.filter(dataset_id__in=list(datasets)).filter(
        Q(dataset__created_by_id=user_id) | Q(assignee_id=user_id)
    ).order_by("-created_at", "-seq")
    return [(job_doc(j), datasets[str(j.dataset_id)]) for j in jobs]


def get_job(job_id) -> dict | None:
    pk = as_uuid(job_id)
    j = Job.objects.filter(pk=pk).first() if pk else None
    return job_doc(j) if j else None


def job_for(user_id: int, job_id) -> tuple[dict, dict] | None:
    job = get_job(job_id)
    if job is None:
        return None
    dataset = get_dataset(job["dataset_id"])
    if dataset is None or not (is_creator(dataset, user_id) or job["assignee_id"] == user_id):
        return None
    return job, dataset


def update_job(job_id: str, **changes) -> None:
    Job.objects.filter(pk=job_id).update(**changes, updated_at=now())


def job_progress(job_ids) -> dict[str, dict[str, int]]:
    out = {j: {"image_count": 0} for j in job_ids}
    if not out:
        return out
    for row in Media.objects.filter(job_id__in=list(out)).values("job_id").annotate(n=Count("id")):
        out[str(row["job_id"])] = {"image_count": row["n"]}
    return out
