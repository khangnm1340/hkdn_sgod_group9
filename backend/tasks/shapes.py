"""Image JSON built from the shared images table.

    image {id, filename, width, height, ordinal, size, checksum, file_url}

Ordinal is zero-based within a job when navigating the editor.
Task-level image lists retain their upload/import order.
"""

from __future__ import annotations

from django.db.models import Q
from django.urls import reverse

from datasets.models import Image


def file_url(image_id: str, request=None) -> str:
    url = reverse(
        "image-file",
        kwargs={"image_id": image_id}
    )

    return request.build_absolute_uri(url) if request is not None else url


def ordinals(
    task_id: str,
    job_id: str | None = None
) -> dict[str, int]:
    """Return image IDs and their zero-based positions."""

    qs = Image.objects.filter(
        task_id=task_id
    )

    if job_id is not None:
        qs = qs.filter(job_id=job_id)

    ids = qs.order_by(
        "order",
        "id"
    ).values_list(
        "id",
        flat=True
    )

    return {
        str(image_id): ordinal
        for ordinal, image_id in enumerate(ids)
    }


def ordinal_of(image: dict) -> int:
    """Return the image position within its job, or task if unassigned."""

    qs = Image.objects.filter(
        task_id=image["task_id"]
    )

    if image.get("job_id") is not None:
        qs = qs.filter(
            job_id=image["job_id"]
        )

    return qs.filter(
        Q(order__lt=image["order"])
        |
        Q(
            order=image["order"],
            id__lt=image["_id"]
        )
    ).count()


def image_read(
    image: dict,
    ordinal: int | None = None,
    request=None
) -> dict:

    return {
        "id": image["_id"],
        "filename": image["original_filename"],
        "width": image["width"],
        "height": image["height"],

        "ordinal": (
            ordinal_of(image)
            if ordinal is None
            else ordinal
        ),

        "size": image["size_bytes"],
        "checksum": image["sha256"],
        "file_url": file_url(image["_id"], request),
    }