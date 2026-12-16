"""Business rules for annotation jobs and Ground Truth jobs (PostgreSQL)."""

from __future__ import annotations

import random

from django.db import IntegrityError, transaction

from annotations.models import Annotation
from store.db import as_uuid, now

from . import repo
from .constants import FrameSelectionMethod, JobStatus, JobType
from .models import GroundTruthImage, Image, Job, Task


class NotEnoughImages(Exception):
    """Raised when a job asks for more images than are available."""

    def __init__(self, free: int):
        super().__init__(f"only {free} available images")
        self.free = free


class GroundTruthJobAlreadyExists(Exception):
    """Raised when a task already has its single Ground Truth job."""


class NotGroundTruthJob(Exception):
    """Raised when a Ground Truth operation targets a regular annotation job."""


class InvalidGroundTruthSelection(Exception):
    """Raised when Ground Truth image selection parameters are invalid."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class GroundTruthValidationError(Exception):
    """Raised when a Ground Truth job is not ready to be validated for Automated QC."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def create_job(
    task: dict,
    creator_id: int,
    quantity: int,
) -> dict:
    """Create an annotation job and allocate the oldest ``quantity`` unassigned images to it.

    Runs in one transaction and locks the task row first, so two jobs
    created at the same moment are serialized and never receive the same image.
    """

    task_id = task["_id"]

    with transaction.atomic():
        task_obj = Task.objects.select_for_update().get(pk=task_id)

        free_ids = list(
            Image.objects.filter(
                task_id=task_id,
                job__isnull=True,
            )
            .order_by("order", "id")
            .values_list("id", flat=True)[:quantity]
        )

        if len(free_ids) < quantity:
            raise NotEnoughImages(
                repo.count_images(
                    task_id,
                    unassigned=True,
                )
            )

        t = now()

        task_obj.job_seq += 1
        task_obj.updated_at = t
        task_obj.save(update_fields=["job_seq", "updated_at"])

        job = Job.objects.create(
            task_id=task_id,
            seq=task_obj.job_seq,
            job_type=JobType.ANNOTATION,
            status=JobStatus.IN_PROGRESS,
            quantity=quantity,
            created_by_id=creator_id,
            created_at=t,
            updated_at=t,
        )

        Image.objects.filter(pk__in=free_ids).update(job=job)

    return repo.job_doc(job)


def _select_random_ids(pool_ids: list, count: int, seed: str | int | None = None) -> list:
    """Randomly sample ``count`` distinct IDs from ``pool_ids``.

    Uses a deterministic PRNG when ``seed`` is supplied, otherwise SystemRandom.
    """
    if seed is not None and str(seed) != "":
        rng = random.Random(str(seed))
    else:
        rng = random.SystemRandom()
    return rng.sample(pool_ids, count)


def _resolve_task_image_selection(
    task_id: str,
    *,
    quantity: int | None = None,
    percentage: float | None = None,
    image_ids: list | None = None,
    frame_selection_method: str | None = None,
    seed: str | int | None = None,
) -> tuple[list, str]:
    """Resolve and validate the image UUIDs to include in a Ground Truth job.

    Selects from ALL images of the task regardless of whether they are already
    assigned to an annotation job, without copying or modifying ``Image.job``.
    Returns ``(selected_uuid_list, resolved_selection_method)``.
    """
    all_ids = list(
        Image.objects.filter(task_id=task_id)
        .order_by("order", "id")
        .values_list("id", flat=True)
    )
    total = len(all_ids)
    all_set = set(all_ids)

    method = frame_selection_method
    if method is None:
        method = FrameSelectionMethod.MANUAL if image_ids is not None else FrameSelectionMethod.RANDOM

    if method == FrameSelectionMethod.MANUAL:
        if not image_ids:
            raise InvalidGroundTruthSelection(
                "validation_error",
                "Vui lòng chọn ít nhất 1 ảnh cho Ground Truth Job.",
            )
        parsed = []
        seen = set()
        for raw_id in image_ids:
            uid = as_uuid(raw_id)
            if uid is None or uid not in all_set:
                raise InvalidGroundTruthSelection(
                    "invalid_image_ids",
                    "Danh sách ảnh chứa ảnh không tồn tại hoặc không thuộc task này.",
                )
            if uid not in seen:
                seen.add(uid)
                parsed.append(uid)
        return parsed, FrameSelectionMethod.MANUAL

    # Random selection from all images in the task
    if total == 0:
        raise NotEnoughImages(0)

    target_count = quantity
    if target_count is None and percentage is not None:
        if percentage <= 0 or percentage > 100:
            raise InvalidGroundTruthSelection(
                "validation_error",
                "Tỉ lệ phần trăm phải lớn hơn 0 và nhỏ hơn hoặc bằng 100.",
            )
        target_count = max(1, min(total, round(total * percentage / 100.0)))

    if target_count is None:
        raise InvalidGroundTruthSelection(
            "validation_error",
            "Cần cung cấp số lượng ảnh (quantity), tỉ lệ phần trăm (percentage) hoặc danh sách ảnh (image_ids).",
        )

    if target_count < 1:
        raise InvalidGroundTruthSelection(
            "validation_error",
            "Số lượng ảnh Ground Truth phải lớn hơn hoặc bằng 1.",
        )

    if target_count > total:
        raise NotEnoughImages(total)

    picked = _select_random_ids(all_ids, target_count, seed=seed)
    return picked, FrameSelectionMethod.RANDOM


def create_ground_truth_job(
    task: dict,
    creator_id: int,
    *,
    quantity: int | None = None,
    percentage: float | None = None,
    image_ids: list | None = None,
    frame_selection_method: str | None = None,
    seed: str | int | None = None,
) -> dict:
    """Create the single Ground Truth job for a task.

    * Enforces at most one Ground Truth job per task (under task row lock + DB constraint).
    * Links selected images via ``GroundTruthImage`` without copying images or
      altering ``Image.job``.
    """
    task_id = task["_id"]
    seed_str = str(seed) if seed is not None and str(seed) != "" else None

    try:
        with transaction.atomic():
            task_obj = Task.objects.select_for_update().get(pk=task_id)

            if Job.objects.filter(task_id=task_id, job_type=JobType.GROUND_TRUTH).exists():
                raise GroundTruthJobAlreadyExists()

            selected_ids, method = _resolve_task_image_selection(
                task_id,
                quantity=quantity,
                percentage=percentage,
                image_ids=image_ids,
                frame_selection_method=frame_selection_method,
                seed=seed_str,
            )

            t = now()
            task_obj.job_seq += 1
            task_obj.updated_at = t
            task_obj.save(update_fields=["job_seq", "updated_at"])

            job = Job.objects.create(
                task_id=task_id,
                seq=task_obj.job_seq,
                job_type=JobType.GROUND_TRUTH,
                frame_selection_method=method,
                seed=seed_str if method == FrameSelectionMethod.RANDOM else None,
                status=JobStatus.IN_PROGRESS,
                quantity=len(selected_ids),
                created_by_id=creator_id,
                created_at=t,
                updated_at=t,
            )

            GroundTruthImage.objects.bulk_create([
                GroundTruthImage(job=job, image_id=img_id, created_at=t)
                for img_id in selected_ids
            ])
    except IntegrityError as exc:
        if Job.objects.filter(task_id=task_id, job_type=JobType.GROUND_TRUTH).exists():
            raise GroundTruthJobAlreadyExists() from exc
        raise

    return repo.job_doc(job)


def _require_gt_job(job: dict) -> None:
    if job.get("job_type") != JobType.GROUND_TRUTH:
        raise NotGroundTruthJob()


def add_ground_truth_images(
    job: dict,
    task: dict,
    *,
    image_ids: list | None = None,
    random_count: int | None = None,
    seed: str | int | None = None,
) -> tuple[dict, int]:
    """Add images from the task into an existing GT job without modifying ``Image.job``."""
    _require_gt_job(job)
    job_id = job["_id"]
    task_id = task["_id"]

    with transaction.atomic():
        job_obj = Job.objects.select_for_update().get(pk=job_id)
        existing_ids = set(
            GroundTruthImage.objects.filter(job_id=job_id).values_list("image_id", flat=True)
        )
        all_task_ids = list(
            Image.objects.filter(task_id=task_id)
            .order_by("order", "id")
            .values_list("id", flat=True)
        )
        all_task_set = set(all_task_ids)

        to_add = []
        if image_ids is not None:
            if not image_ids:
                raise InvalidGroundTruthSelection(
                    "validation_error",
                    "Danh sách image_ids không được rỗng.",
                )
            seen = set()
            for raw_id in image_ids:
                uid = as_uuid(raw_id)
                if uid is None or uid not in all_task_set:
                    raise InvalidGroundTruthSelection(
                        "invalid_image_ids",
                        "Danh sách ảnh chứa ảnh không tồn tại hoặc không thuộc task này.",
                    )
                if uid not in existing_ids and uid not in seen:
                    seen.add(uid)
                    to_add.append(uid)
        elif random_count is not None:
            if random_count < 1:
                raise InvalidGroundTruthSelection(
                    "validation_error",
                    "random_count phải lớn hơn hoặc bằng 1.",
                )
            remaining = [uid for uid in all_task_ids if uid not in existing_ids]
            if random_count > len(remaining):
                raise NotEnoughImages(len(remaining))
            to_add = _select_random_ids(remaining, random_count, seed=seed)
        else:
            raise InvalidGroundTruthSelection(
                "validation_error",
                "Cần cung cấp image_ids hoặc random_count.",
            )

        t = now()
        if to_add:
            GroundTruthImage.objects.bulk_create([
                GroundTruthImage(job=job_obj, image_id=uid, created_at=t)
                for uid in to_add
            ])
            new_total = len(existing_ids) + len(to_add)
            update_fields = ["quantity", "updated_at"]
            job_obj.quantity = new_total
            job_obj.updated_at = t
            if job_obj.is_validated:
                job_obj.is_validated = False
                job_obj.validated_at = None
                job_obj.validated_by = None
                job_obj.status = JobStatus.IN_PROGRESS
                update_fields += ["is_validated", "validated_at", "validated_by", "status"]
            job_obj.save(update_fields=update_fields)
            repo.touch(task_id)

    return repo.job_doc(job_obj), len(to_add)


def replace_ground_truth_images(
    job: dict,
    task: dict,
    *,
    image_ids: list | None = None,
    quantity: int | None = None,
    percentage: float | None = None,
    frame_selection_method: str | None = None,
    seed: str | int | None = None,
) -> dict:
    """Replace the GT job's image set without copying images or touching ``Image.job``."""
    _require_gt_job(job)
    job_id = job["_id"]
    task_id = task["_id"]
    seed_str = str(seed) if seed is not None and str(seed) != "" else None

    with transaction.atomic():
        job_obj = Job.objects.select_for_update().get(pk=job_id)
        selected_ids, method = _resolve_task_image_selection(
            task_id,
            quantity=quantity,
            percentage=percentage,
            image_ids=image_ids,
            frame_selection_method=frame_selection_method,
            seed=seed_str,
        )
        selected_set = set(selected_ids)
        existing_set = set(
            GroundTruthImage.objects.filter(job_id=job_id).values_list("image_id", flat=True)
        )
        removed_ids = existing_set - selected_set
        added_ids = [uid for uid in selected_ids if uid not in existing_set]

        t = now()
        if removed_ids:
            GroundTruthImage.objects.filter(job_id=job_id, image_id__in=removed_ids).delete()
            # Clean up GT annotations ONLY for images removed from this GT job.
            Annotation.objects.filter(
                job_id=job_id,
                is_ground_truth=True,
                image_id__in=removed_ids,
            ).delete()

        if added_ids:
            GroundTruthImage.objects.bulk_create([
                GroundTruthImage(job=job_obj, image_id=uid, created_at=t)
                for uid in added_ids
            ])

        job_obj.quantity = len(selected_ids)
        job_obj.frame_selection_method = method
        job_obj.seed = seed_str if method == FrameSelectionMethod.RANDOM else None
        job_obj.updated_at = t
        if job_obj.last_image_id and job_obj.last_image_id not in selected_set:
            job_obj.last_image_id = None
        if job_obj.is_validated:
            job_obj.is_validated = False
            job_obj.validated_at = None
            job_obj.validated_by = None
            job_obj.status = JobStatus.IN_PROGRESS
        job_obj.save(
            update_fields=[
                "quantity",
                "frame_selection_method",
                "seed",
                "last_image",
                "is_validated",
                "validated_at",
                "validated_by",
                "status",
                "updated_at",
            ]
        )
        repo.touch(task_id)

    return repo.job_doc(job_obj)


def remove_ground_truth_image(job: dict, task: dict, image_id: str) -> bool:
    """Remove a single image from a GT job without deleting the image or regular annotations."""
    _require_gt_job(job)
    job_id = job["_id"]
    image_pk = as_uuid(image_id)
    if image_pk is None:
        return False

    with transaction.atomic():
        job_obj = Job.objects.select_for_update().get(pk=job_id)
        deleted_count, _ = GroundTruthImage.objects.filter(
            job_id=job_id,
            image_id=image_pk,
        ).delete()
        if deleted_count == 0:
            return False

        # Delete ONLY GT annotations belonging to this GT job for this image.
        Annotation.objects.filter(
            job_id=job_id,
            is_ground_truth=True,
            image_id=image_pk,
        ).delete()

        t = now()
        job_obj.quantity = GroundTruthImage.objects.filter(job_id=job_id).count()
        job_obj.updated_at = t
        if job_obj.last_image_id == image_pk:
            job_obj.last_image_id = None
        if job_obj.is_validated:
            job_obj.is_validated = False
            job_obj.validated_at = None
            job_obj.validated_by = None
            job_obj.status = JobStatus.IN_PROGRESS
        job_obj.save(
            update_fields=[
                "quantity",
                "last_image",
                "is_validated",
                "validated_at",
                "validated_by",
                "status",
                "updated_at",
            ]
        )
        repo.touch(task["_id"])

    return True


def validate_ground_truth_job(job: dict, user_id: int) -> tuple[dict, dict]:
    """Confirm that a Ground Truth job is complete and ready for Automated QC."""
    _require_gt_job(job)
    job_id = job["_id"]

    with transaction.atomic():
        job_obj = Job.objects.select_for_update().get(pk=job_id)
        summary = repo.ground_truth_validation_summary(job_id)
        if summary["total_images"] == 0:
            raise GroundTruthValidationError(
                "empty_ground_truth",
                "Ground Truth Job chưa có ảnh nào để xác nhận.",
            )
        if summary["annotation_count"] == 0:
            raise GroundTruthValidationError(
                "missing_ground_truth_annotations",
                "Ground Truth Job chưa có annotation chuẩn nào; hãy gán nhãn trước khi xác nhận.",
            )

        t = now()
        job_obj.status = JobStatus.COMPLETED
        job_obj.is_validated = True
        job_obj.validated_at = t
        job_obj.validated_by_id = user_id
        job_obj.updated_at = t
        job_obj.save(
            update_fields=[
                "status",
                "is_validated",
                "validated_at",
                "validated_by",
                "updated_at",
            ]
        )
        repo.touch(job["task_id"])

    return repo.job_doc(job_obj), summary


def unvalidate_ground_truth_job(job: dict) -> dict:
    """Reopen a validated Ground Truth job for further edits."""
    _require_gt_job(job)
    job_id = job["_id"]

    with transaction.atomic():
        job_obj = Job.objects.select_for_update().get(pk=job_id)
        t = now()
        job_obj.status = JobStatus.IN_PROGRESS
        job_obj.is_validated = False
        job_obj.validated_at = None
        job_obj.validated_by = None
        job_obj.updated_at = t
        job_obj.save(
            update_fields=[
                "status",
                "is_validated",
                "validated_at",
                "validated_by",
                "updated_at",
            ]
        )
        repo.touch(job["task_id"])

    return repo.job_doc(job_obj)


def delete_ground_truth_job(job: dict, task: dict) -> None:
    """Delete a Ground Truth job without affecting original images, their annotation jobs,
    or regular annotations.

    CASCADE removes only ``GroundTruthImage`` links and GT ``Annotation`` rows
    where ``job_id == gt_job.id``.
    """
    _require_gt_job(job)
    with transaction.atomic():
        Job.objects.filter(pk=job["_id"], job_type=JobType.GROUND_TRUTH).delete()
        repo.touch(task["_id"])


def refresh_job_status(job_id: str | None) -> None:
    """Job completion is an explicit action by the task creator."""
    return
