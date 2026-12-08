"""Data access for projects (datasets), images (media), annotations and jobs.

Storage: PostgreSQL through the Django ORM (models: datasets.models, annotations.models).
The rest of the code works with plain dicts ("documents") built by the ``*_doc``
functions below, so views and services do not depend on the ORM:

dataset     {_id, name, description, labels, created_by, created_at, updated_at, job_seq, media_seq}
media       {_id, dataset_id, order, original_filename, width, height, mime_type, size_bytes,
             sha256, storage:{folder, path}, job_id, review_status, uploaded_by, import_batch_id, created_at}
annotation  {_id, dataset_id, media_id, n, kind, label, x1, y1, x2, y2, transcription,
             status, review:{by, at}|None, version, source, import_batch_id,
             created_by, updated_by, created_at, updated_at}
job         {_id, dataset_id, seq, assignee_id, stage, status, quantity, created_by, created_at, updated_at}

There are no member roles: ``created_by`` is the owner of a project, and a user given a
job (``assignee_id``) may open the project and work on that job (is_owner / can_edit / can_review).

Ids are UUID strings; user ids are the integer keys of the User table.
Coordinates are pixels with three decimals, origin at the top-left corner.
"""

from __future__ import annotations

import re

from django.db import transaction
from django.db.models import Count, F, Q, Sum

from annotations.models import Annotation
from store.db import as_uuid, new_id, now
from store.objects import key_of, storage_ref

from .constants import Kind, Review, Stage
from .models import Dataset, Job, Media

_UNSET = object()


def _sid(v) -> str | None:
    return None if v is None else str(v)


def r3(v) -> float:
    """Round a coordinate to three decimals (what we store and compare)."""
    return round(float(v), 3)


# ---------------------------------------------------------------- datasets


DEFAULT_LABELS = [
    {"name": "ocr", "shape": "rectangle", "color": "#d97706"},
    {"name": "face", "shape": "rectangle", "color": "#2563eb"},
]
LABEL_SHAPES = ("any", "rectangle")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def project_labels(dataset: dict) -> list[dict]:
    """Labels of a project; old documents without the field get the defaults."""
    labels = dataset.get("labels")
    return [dict(lbl) for lbl in DEFAULT_LABELS] if labels is None else labels


_AUTO_COLORS = ["#33ddff", "#fa3253", "#34d1b7", "#ff007c", "#ff6037", "#ddff33", "#24b353", "#b83df5",
                "#66ff66", "#32b7fa", "#ffcc33", "#83e070", "#fafa37", "#5986b3", "#8c78f0", "#ff6a4d"]


def labels_from_names(names, existing: list[dict] | None = None) -> list[dict]:
    """CVAT import_labels_to_project(): new labels of type "any" with automatic colours."""
    used = {lbl["color"] for lbl in existing or []}
    palette = [c for c in _AUTO_COLORS if c not in used] or _AUTO_COLORS
    return [{"name": n, "shape": "any", "color": palette[i % len(palette)]} for i, n in enumerate(names)]


def clean_labels(raw) -> tuple[list[dict] | None, str | None]:
    """Validate the "Label" rows of Create Project: (labels, None) or (None, error message).

    Each label: name (1-60 chars, unique ignoring case), shape ("any" | "rectangle"),
    color ("#rrggbb"). ``None`` / missing means "use the default ocr + face labels".
    """
    if raw is None:
        return [dict(lbl) for lbl in DEFAULT_LABELS], None
    if not isinstance(raw, list) or not raw:
        return None, "Cần ít nhất một label."
    if len(raw) > 50:
        return None, "Tối đa 50 label."
    out, seen = [], set()
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            return None, f"Label #{i} không hợp lệ."
        name = str(item.get("name") or "").strip()
        if not name:
            return None, f"Label #{i}: Please specify a name"
        if len(name) > 60:
            return None, f"Label #{i}: tên tối đa 60 ký tự."
        if name.lower() in seen:
            return None, f'Label "{name}" bị trùng tên.'
        seen.add(name.lower())
        shape = item.get("shape") or "any"
        if shape not in LABEL_SHAPES:
            return None, f'Label "{name}": hình dạng phải là "any" hoặc "rectangle".'
        color = str(item.get("color") or "#9ca3af")
        if not _HEX.match(color):
            return None, f'Label "{name}": màu phải có dạng #rrggbb.'
        out.append({"name": name, "shape": shape, "color": color.lower()})
    return out, None



# ---------------------------------------------------------------- dict <-> row


def dataset_doc(d: Dataset) -> dict:
    return {
        "_id": str(d.id), "name": d.name, "description": d.description,
        "labels": d.labels if d.labels is not None else None,
        "created_by": d.created_by_id, "created_at": d.created_at, "updated_at": d.updated_at,
        "job_seq": d.job_seq, "media_seq": d.media_seq,
    }


def media_doc(m: Media) -> dict:
    return {
        "_id": str(m.id), "dataset_id": str(m.dataset_id), "order": m.order,
        "original_filename": m.original_filename, "width": m.width, "height": m.height,
        "mime_type": m.mime_type, "size_bytes": m.size_bytes, "sha256": m.sha256,
        "storage": storage_ref(m.file_path), "job_id": _sid(m.job_id), "review_status": m.review_status,
        "uploaded_by": m.uploaded_by_id, "import_batch_id": m.import_batch_id, "created_at": m.created_at,
    }


def annotation_doc(a: Annotation) -> dict:
    return {
        "_id": str(a.id), "dataset_id": str(a.dataset_id), "media_id": str(a.media_id), "n": a.n,
        "kind": a.kind, "label": a.label, "x1": a.x1, "y1": a.y1, "x2": a.x2, "y2": a.y2,
        "transcription": a.transcription, "status": a.status,
        "review": {"by": a.reviewed_by_id, "at": a.reviewed_at} if a.reviewed_at else None,
        "version": a.version, "source": a.source, "import_batch_id": a.import_batch_id,
        "created_by": a.created_by_id, "updated_by": a.updated_by_id,
        "created_at": a.created_at, "updated_at": a.updated_at,
    }


def job_doc(j: Job) -> dict:
    return {
        "_id": str(j.id), "dataset_id": str(j.dataset_id), "seq": j.seq, "assignee_id": j.assignee_id,
        "stage": j.stage, "status": j.status, "quantity": j.quantity, "created_by": j.created_by_id,
        "created_at": j.created_at, "updated_at": j.updated_at,
    }


def _media_row(doc: dict) -> Media:
    return Media(
        id=doc["_id"], dataset_id=doc["dataset_id"], order=doc["order"],
        original_filename=doc["original_filename"], width=doc["width"], height=doc["height"],
        mime_type=doc["mime_type"], size_bytes=doc["size_bytes"], sha256=doc["sha256"],
        file_path=key_of(doc["storage"]), job_id=doc.get("job_id"), review_status=doc["review_status"],
        uploaded_by_id=doc["uploaded_by"], import_batch_id=doc.get("import_batch_id"), created_at=doc["created_at"],
    )


def _annotation_row(doc: dict) -> Annotation:
    review = doc.get("review") or {}
    return Annotation(
        id=doc["_id"], dataset_id=doc["dataset_id"], media_id=doc["media_id"], n=doc["n"], kind=doc["kind"],
        label=doc["label"], x1=doc["x1"], y1=doc["y1"], x2=doc["x2"], y2=doc["y2"],
        transcription=doc.get("transcription"), status=doc["status"],
        reviewed_by_id=review.get("by"), reviewed_at=review.get("at"), version=doc.get("version", 1),
        source=doc.get("source", "manual"), import_batch_id=doc.get("import_batch_id"),
        created_by_id=doc.get("created_by"), updated_by_id=doc.get("updated_by"),
        created_at=doc["created_at"], updated_at=doc["updated_at"],
    )


# ---------------------------------------------------------------- datasets


def create_dataset(name: str, description: str, owner_id: int, labels: list[dict] | None = None,
                   media_count: int = 0, dataset_id: str | None = None) -> dict:
    """Insert a project owned by ``owner_id`` (created_by); returns its document."""
    t = now()
    d = Dataset.objects.create(
        id=dataset_id or new_id(), name=name, description=description,
        labels=labels if labels is not None else [dict(lbl) for lbl in DEFAULT_LABELS],
        created_by_id=owner_id, created_at=t, updated_at=t, media_seq=media_count,
    )
    return dataset_doc(d)


def is_owner(dataset: dict | None, user_id: int) -> bool:
    """The owner of a project is the user who created it."""
    return dataset is not None and dataset["created_by"] == user_id


def _visible(user_id: int):
    """Projects a user may open: the ones they own and the ones where they were given a job."""
    return Q(created_by_id=user_id) | Q(jobs__assignee_id=user_id)


def datasets_for(user_id: int, search: str | None = None) -> list[dict]:
    qs = Dataset.objects.filter(_visible(user_id))
    if search and search.strip():
        qs = qs.filter(name__icontains=search.strip())
    return [dataset_doc(d) for d in qs.order_by("-created_at", "id").distinct()]


def get_dataset(dataset_id) -> dict | None:
    """The project whatever the user (background workers, admin commands)."""
    pk = as_uuid(dataset_id)
    d = Dataset.objects.filter(pk=pk).first() if pk else None
    return dataset_doc(d) if d else None


def dataset_for(user_id: int, dataset_id) -> dict | None:
    """The project if ``user_id`` owns it or was given a job in it, else None (callers answer 404)."""
    pk = as_uuid(dataset_id)
    if pk is None:
        return None
    d = Dataset.objects.filter(Q(pk=pk) & _visible(user_id)).distinct().first()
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


def touch(dataset_id: str) -> None:
    Dataset.objects.filter(pk=dataset_id).update(updated_at=now())


def set_labels_if_empty(dataset_id: str, labels: list[dict]) -> None:
    """A project created without labels takes the labels of its first import (CVAT does the same)."""
    with transaction.atomic():
        d = Dataset.objects.select_for_update().filter(pk=dataset_id).first()
        if d is not None and not d.labels:
            d.labels = labels
            d.updated_at = now()
            d.save(update_fields=["labels", "updated_at"])


def next_job_seq(dataset_id: str) -> int:
    """Next job number of a project (row lock, so two jobs never get the same number)."""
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
    """Remove the project row; images, annotations, jobs, batches and requests follow (CASCADE)."""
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


def get_media(media_id) -> dict | None:
    pk = as_uuid(media_id)
    m = Media.objects.filter(pk=pk).first() if pk else None
    return media_doc(m) if m else None


def media_for(user_id: int, media_id) -> tuple[dict, dict] | None:
    """(media, dataset) if the user owns the project or the image is in a job given to them, else None."""
    media = get_media(media_id)
    if media is None:
        return None
    dataset = get_dataset(media["dataset_id"])
    if dataset is None:
        return None
    if is_owner(dataset, user_id):
        return media, dataset
    job = get_job(media["job_id"]) if media["job_id"] else None
    return (media, dataset) if job is not None and job["assignee_id"] == user_id else None


def insert_media(docs: list[dict]) -> None:
    Media.objects.bulk_create([_media_row(d) for d in docs])


def delete_media(media_id: str) -> None:
    """Delete one image row; its annotations follow (CASCADE)."""
    Media.objects.filter(pk=media_id).delete()


def count_media(dataset_id: str, unassigned: bool = False) -> int:
    qs = Media.objects.filter(dataset_id=dataset_id)
    return qs.filter(job__isnull=True).count() if unassigned else qs.count()


def set_review_status(media_ids, status: str) -> None:
    Media.objects.filter(pk__in=list(media_ids)).update(review_status=status)


def sync_review_status(media_ids) -> None:
    """After a bulk change of annotations: labeled+unlabeled -> pending, empty+pending -> unlabeled.

    Approved / rejected images keep their state; a reviewer decides those.
    """
    ids = list(media_ids)
    if not ids:
        return
    labeled = {str(i) for i in Annotation.objects.filter(media_id__in=ids).values_list("media_id", flat=True)}
    if labeled:
        Media.objects.filter(pk__in=list(labeled), review_status=Review.UNLABELED).update(review_status=Review.PENDING)
    empty = [i for i in ids if str(i) not in labeled]
    if empty:
        Media.objects.filter(pk__in=empty, review_status=Review.PENDING).update(review_status=Review.UNLABELED)


# ---------------------------------------------------------------- annotations


def new_annotation_doc(dataset_id: str, media_id: str, n: int, kind: str, x1, y1, x2, y2,
                       transcription, user_id: int, source: str, batch_id: str | None = None,
                       t=None, label: str | None = None) -> dict:
    t = t or now()
    return {
        "_id": new_id(), "dataset_id": dataset_id, "media_id": media_id, "n": n, "kind": kind,
        "label": label or kind,
        "x1": r3(x1), "y1": r3(y1), "x2": r3(x2), "y2": r3(y2),
        "transcription": transcription if kind == Kind.OCR else None,
        "status": Review.PENDING, "review": None, "version": 1, "source": source,
        "import_batch_id": batch_id, "created_by": user_id, "updated_by": user_id,
        "created_at": t, "updated_at": t,
    }


def insert_annotations(docs: list[dict]) -> None:
    Annotation.objects.bulk_create([_annotation_row(d) for d in docs])


def delete_annotations(media_ids) -> int:
    """Delete every annotation of these images; returns how many were removed."""
    return Annotation.objects.filter(media_id__in=list(media_ids)).delete()[0]


def review_annotations(media_id: str, decision: str, user_id: int, t) -> None:
    Annotation.objects.filter(media_id=media_id).update(status=decision, reviewed_by_id=user_id,
                                                        reviewed_at=t, updated_at=t)


def annotations_for(media_ids) -> list[dict]:
    ids = list(media_ids)
    if not ids:
        return []
    qs = Annotation.objects.filter(media_id__in=ids).order_by("created_at", "n", "id")
    return [annotation_doc(a) for a in qs]


def annotation_counts(media_ids) -> dict[str, dict[str, int]]:
    ids = list(media_ids)
    out = {m: {Kind.OCR: 0, Kind.FACE: 0} for m in ids}
    if not ids:
        return out
    for row in Annotation.objects.filter(media_id__in=ids).values("media_id", "kind").annotate(n=Count("id")):
        out[str(row["media_id"])][row["kind"]] = row["n"]
    return out


def annotation_key(media_id: str, a: dict) -> tuple:
    """Identity used to skip exact duplicates on "merge" imports."""
    return (str(media_id), a["kind"], r3(a["x1"]), r3(a["y1"]), r3(a["x2"]), r3(a["y2"]), a.get("transcription"))


# ---------------------------------------------------------------- jobs


def can_edit(job: dict | None, dataset: dict, user_id: int) -> bool:
    """Change boxes of an image: the project owner, or the user the image's job is given to."""
    return is_owner(dataset, user_id) or (job is not None and job["assignee_id"] == user_id)


def can_review(job: dict | None, dataset: dict, user_id: int) -> bool:
    """Approve / reject an image: the project owner, or the assignee of a job in the reviewer stage."""
    if is_owner(dataset, user_id):
        return True
    return job is not None and job["assignee_id"] == user_id and job["stage"] == Stage.REVIEWER


def jobs_for(user_id: int, dataset_id: str | None = None) -> list[tuple[dict, dict]]:
    """(job, dataset) pairs the user may see, newest first: every job of the projects they own,
    and the jobs given to them in other projects."""
    qs = Job.objects.filter(Q(dataset__created_by_id=user_id) | Q(assignee_id=user_id))
    if dataset_id is not None:
        pk = as_uuid(dataset_id)
        if pk is None:
            return []
        qs = qs.filter(dataset_id=pk)
    jobs = list(qs.order_by("-created_at", "-seq"))
    datasets = {str(d.id): dataset_doc(d) for d in Dataset.objects.filter(pk__in={j.dataset_id for j in jobs})}
    return [(job_doc(j), datasets[str(j.dataset_id)]) for j in jobs]


def get_job(job_id) -> dict | None:
    pk = as_uuid(job_id)
    j = Job.objects.filter(pk=pk).first() if pk else None
    return job_doc(j) if j else None


def job_for(user_id: int, job_id) -> tuple[dict, dict] | None:
    """(job, dataset) if the user owns the project or the job is given to them, else None."""
    job = get_job(job_id)
    if job is None:
        return None
    dataset = get_dataset(job["dataset_id"])
    if dataset is None or not (is_owner(dataset, user_id) or job["assignee_id"] == user_id):
        return None
    return job, dataset


def update_job(job_id: str, **changes) -> None:
    Job.objects.filter(pk=job_id).update(**changes, updated_at=now())


def job_progress(job_ids) -> dict[str, dict[str, int]]:
    out = {j: {"image_count": 0, "approved_count": 0} for j in job_ids}
    if not out:
        return out
    for row in (Media.objects.filter(job_id__in=list(out)).values("job_id")
                .annotate(n=Count("id"), ok=Count("id", filter=Q(review_status=Review.APPROVED)))):
        out[str(row["job_id"])] = {"image_count": row["n"], "approved_count": row["ok"]}
    return out
