"""Run one configured AI provider across the images of a split task."""

import logging
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import close_old_connections, transaction
from django.http import Http404
from django.utils.module_loading import import_string
from rest_framework.exceptions import ValidationError

from annotations.views import _validate_one
from imports.services import write_annotation_snapshots
from organizations.models import Organization
from store.objects import get_store

from . import repo
from .models import AILabelTag, Image, JobMode


logger = logging.getLogger(__name__)
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ai-label")


def _confidence(prediction):
    try:
        value = Decimal(str(prediction["confidence"]))
    except (KeyError, TypeError, InvalidOperation) as exc:
        raise ValidationError({"confidence": "Provide a number from 0 to 1 for each annotation."}) from exc
    if not value.is_finite() or not 0 <= value <= 1:
        raise ValidationError({"confidence": "Provide a number from 0 to 1 for each annotation."})
    return value


@transaction.atomic
def apply_prediction(image_id, predictions):
    """Commit a successful result once. A provider failure leaves the image pending."""
    candidate = Image.objects.filter(pk=image_id, job__mode=JobMode.AI_LABEL).values_list(
        "task__organization_id", flat=True,
    ).first()
    if candidate is None:
        raise Http404
    Organization.objects.select_for_update().get(pk=candidate)
    image = Image.objects.select_related("task").filter(pk=image_id, job__mode=JobMode.AI_LABEL).first()
    if image is None:
        raise Http404
    if image.ai_tag is not None:
        return image.ai_tag
    if not isinstance(predictions, list) or any(not isinstance(row, dict) for row in predictions):
        raise ValidationError({"predictions": "Expected a list of annotation objects."})

    low = sum(_confidence(row) < Decimal("0.90") for row in predictions)
    if not predictions or low * 4 >= len(predictions):
        image.ai_tag = AILabelTag.RETURN
    else:
        image_doc = repo.image_doc(image)
        task_doc = repo.task_doc(image.task)
        docs = []
        for index, prediction in enumerate(predictions, 1):
            values, bbox = _validate_one(prediction, image_doc, task_doc)
            docs.append(repo.new_annotation_doc(
                task_doc["_id"], image_doc["_id"], index, values["kind"], *bbox,
                values["text_value"], None, "ai",
                shape_type=values["shape_type"], points=values["points"], attributes=values["attributes"],
            ))
        repo.insert_annotations(docs)
        image.ai_tag = AILabelTag.CORRECT
        write_annotation_snapshots([image_doc])
    image.save(update_fields=["ai_tag"])
    repo.touch(image.task_id)
    return image.ai_tag


def run_task_predictions(task_id, provider):
    """Process all pending AI images for this task. Retry leaves existing work intact."""
    pending = Image.objects.filter(task_id=task_id, job__mode=JobMode.AI_LABEL, ai_tag__isnull=True)
    processed = failed = 0
    for image in pending.order_by("order", "pk").iterator():
        try:
            predictions = provider(
                get_store().get(image.file_path), image_id=image.pk, job_id=image.job_id, task_id=image.task_id,
            )
            apply_prediction(image.pk, predictions)
        except Http404:
            continue  # The task was deleted while the provider was processing an image.
        except Exception:
            failed += 1
            logger.exception("AI Label failed for image %s in task %s", image.pk, task_id)
        else:
            processed += 1
    return processed, failed


def _run_background(task_id):
    close_old_connections()
    try:
        run_task_predictions(task_id, import_string(settings.AI_LABEL_PROVIDER))
    except Exception:
        logger.exception("Unable to start AI Label for task %s", task_id)
    finally:
        close_old_connections()


def enqueue_task_predictions(task_id):
    executor.submit(_run_background, task_id)
