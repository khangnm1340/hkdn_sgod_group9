"""Access rules for AI runs: the same ones as manual annotation."""

from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import PermissionDenied

from datasets import repo
from datasets.workflow import assert_annotation_write, can_annotate
from lambda_ai.adapters import save_auto_annotations


def image_for_user(user_id, image_id, *, write=False) -> dict:
    """The image if the user may see it (404 otherwise) and, with write, annotate it (403 otherwise)."""
    found = repo.image_for(user_id, str(image_id))
    if found is None:
        raise Http404
    image, task = found
    if write:
        job = repo.get_job(image["job_id"]) if image["job_id"] else None
        if not can_annotate(image, job, task, user_id):
            raise PermissionDenied("This image is locked or you are not assigned to annotate it.")
    return image


@transaction.atomic
def save_image_annotations(user_id, image, items) -> None:
    """Replace the image's annotations. The rights are checked again: they may change during inference."""
    assert_annotation_write(image["_id"], user_id)
    save_auto_annotations(str(image["task_id"]), image, items, user_id, mode="replace")
