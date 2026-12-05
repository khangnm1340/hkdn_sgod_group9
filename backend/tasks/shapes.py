"""Image JSON of branch thu_create-task-local-image, built from the shared ``media`` table:

    image  {id, filename, width, height, ordinal, size, checksum, file_url}

``ordinal`` is the 0-based position of the image inside its task (upload / import order).
"""

from __future__ import annotations

from django.db.models import Q
from django.urls import reverse

from datasets.models import Media


def file_url(media_id: str, request=None) -> str:
    url = reverse("image-file", kwargs={"image_id": media_id})
    return request.build_absolute_uri(url) if request is not None else url


def ordinals(dataset_id: str) -> dict[str, int]:
    """{media id: 0-based position} for every image of a task."""
    ids = Media.objects.filter(dataset_id=dataset_id).order_by("order", "id").values_list("id", flat=True)
    return {str(i): n for n, i in enumerate(ids)}


def ordinal_of(media: dict) -> int:
    """Position of one image inside its task (one COUNT query)."""
    return Media.objects.filter(dataset_id=media["dataset_id"]).filter(
        Q(order__lt=media["order"]) | Q(order=media["order"], id__lt=media["_id"])).count()


def image_read(m: dict, ordinal: int | None = None, request=None) -> dict:
    return {
        "id": m["_id"], "filename": m["original_filename"], "width": m["width"], "height": m["height"],
        "ordinal": ordinal_of(m) if ordinal is None else ordinal, "size": m["size_bytes"],
        "checksum": m["sha256"], "file_url": file_url(m["_id"], request),
    }
