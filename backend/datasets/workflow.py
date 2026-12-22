from django.db import transaction
from django.http import Http404
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from organizations.access import MANAGERS, assigned_filter, manager_filter, manages_task
from organizations.models import Membership, Organization

from .constants import JobStatus
from .models import (
    AILabelTag, Image, ImageQCEvent, Job, JobAssignment, JobMode, JobStage, JobState, JobWorkflowEvent, QCStatus,
)


class WorkflowConflict(APIException):
    status_code = 409
    default_code = "workflow_conflict"


EDITABLE_QC = (QCStatus.PENDING, QCStatus.REJECTED)
EDITABLE_STATES = (JobState.NEW, JobState.IN_PROGRESS, JobState.REJECTED)


def can_annotate(image, job, task, user_id):
    if not task.get("organization_id"):
        return task["created_by"] == user_id
    if job is None:
        return manages_task(task, user_id)
    if job["mode"] == JobMode.AI_LABEL and (
        image["ai_tag"] is None or Image.objects.filter(job_id=job["_id"], ai_tag__isnull=True).exists()
    ):
        return False
    return (
        job["assignee_id"] == user_id and job["stage"] == JobStage.ANNOTATION
        and job["state"] in EDITABLE_STATES and image["qc_status"] in EDITABLE_QC
        and Membership.objects.filter(organization_id=task["organization_id"], user_id=user_id).exists()
    )


def assert_annotation_write(image_id, user_id):
    """Called inside the annotation transaction to serialize edits with QC."""
    from . import repo

    image = repo.get_image(image_id)
    if image is None:
        raise Http404
    task = repo.get_task(image["task_id"])
    if task is None:
        raise Http404
    if not task["organization_id"]:
        return
    Organization.objects.select_for_update().get(pk=task["organization_id"])
    # A job may just have been created for this image. Re-read after locking.
    image = repo.get_image(image_id)
    if image is None:
        raise Http404
    job = repo.get_job(image["job_id"]) if image["job_id"] else None
    if not can_annotate(image, job, task, user_id):
        raise PermissionDenied("This image is locked or you are not assigned to annotate it.")


def assert_bulk_annotation_write(task, user_id, image_keys):
    """Check the exact write scope while holding the same lock as workflow operations."""
    if not task.get("organization_id"):
        return
    Organization.objects.select_for_update().get(pk=task["organization_id"])
    if not manages_task(task, user_id):
        raise PermissionDenied("Only organization managers can import annotations.")
    images = Image.objects.filter(pk__in=image_keys).select_related("job")
    for image in images:
        job = image.job
        if job and (job.mode == JobMode.AI_LABEL or job.stage != JobStage.ANNOTATION or job.state not in EDITABLE_STATES
                    or image.qc_status not in EDITABLE_QC):
            raise WorkflowConflict("The import includes images that are locked for QC.")


def lock_job(job_id, user_id, *, manager=False):
    job = Job.objects.select_related("task").filter(pk=job_id).first()
    if job is None or not job.task.organization_id:
        raise Http404
    Organization.objects.select_for_update().get(pk=job.task.organization_id)
    job = Job.objects.select_for_update(of=("self",)).select_related("task").filter(
        manager_filter(user_id, "task__") | assigned_filter(user_id), pk=job_id,
    ).first()
    if job is None:
        raise Http404
    if manager and not Membership.objects.filter(
        organization_id=job.task.organization_id, user_id=user_id, role__in=MANAGERS,
    ).exists():
        raise PermissionDenied("Only organization managers may assign or move a job.")
    return job


def _ensure_independent_validator(job, user_id):
    if job.assignment_history.filter(stage=JobStage.ANNOTATION, assignee_id=user_id).exists():
        raise WorkflowConflict("An annotation assignee cannot validate this job.")


def assign_locked(job, assignee_id, actor_id):
    membership = Membership.objects.filter(
        organization_id=job.task.organization_id, user_id=assignee_id, user__is_active=True,
    ).first()
    if membership is None:
        raise ValidationError({"assignee_id": "Choose an active member of this organization."})
    if job.stage == JobStage.VALIDATION:
        _ensure_independent_validator(job, assignee_id)
    if job.stage == JobStage.ACCEPTANCE and membership.role not in MANAGERS:
        raise ValidationError({"assignee_id": "Acceptance must be assigned to an Owner or Supervisor."})
    job.assignee_id = assignee_id
    JobAssignment.objects.create(
        job=job, stage=job.stage, assignee_id=assignee_id, assigned_by_id=actor_id,
    )


def _save_event(job, action, actor_id):
    from store.db import now

    job.updated_at = now()
    job.save(update_fields=["assignee", "stage", "state", "status", "updated_at"])
    JobWorkflowEvent.objects.create(job=job, action=action, stage=job.stage, state=job.state, actor_id=actor_id)


@transaction.atomic
def assign_job(job_id, assignee_id, actor_id):
    job = lock_job(job_id, actor_id, manager=True)
    if job.state == JobState.COMPLETED:
        raise WorkflowConflict("A completed stage cannot be reassigned.")
    if job.assignee_id != assignee_id:
        assign_locked(job, assignee_id, actor_id)
        _save_event(job, "assign", actor_id)
    return job


def _require_assignee(job, user_id):
    if job.assignee_id != user_id:
        raise PermissionDenied("Only the current assignee may perform this action.")


def _require_all_accepted(job):
    if not job.images.exists() or job.images.exclude(qc_status=QCStatus.ACCEPTED).exists():
        raise WorkflowConflict("All images must be accepted before the job can advance.")


TRANSITIONS = {
    "to_validation": (JobStage.ANNOTATION, JobState.COMPLETED, JobStage.VALIDATION, JobState.NEW),
    "return_to_annotation": (JobStage.VALIDATION, JobState.REJECTED, JobStage.ANNOTATION, JobState.REJECTED),
    "to_acceptance": (JobStage.VALIDATION, JobState.COMPLETED, JobStage.ACCEPTANCE, JobState.NEW),
}
ACTIONS = ("start", "submit", *TRANSITIONS, "accept", "done")


def _finish_ai_job(job, action, actor_id, assignee_id, empty_image_ids):
    if action not in ("start", "done") or assignee_id is not None:
        raise WorkflowConflict("AI Label jobs support only start and done.")
    _require_assignee(job, actor_id)
    if action == "done" and job.state == JobState.COMPLETED:
        return
    if job.images.filter(ai_tag__isnull=True).exists():
        raise WorkflowConflict("Wait for AI Label to finish processing the job.")
    if action == "start" and job.state == JobState.NEW:
        job.state = JobState.IN_PROGRESS
    elif action == "done" and job.state in (JobState.NEW, JobState.IN_PROGRESS):
        empty_returns = job.images.filter(ai_tag=AILabelTag.RETURN, annotations__isnull=True)
        remaining = set(empty_returns.values_list("pk", flat=True))
        confirmed = set(empty_image_ids)
        if confirmed - remaining:
            raise ValidationError({"empty_image_ids": "Choose only returned images without annotations in this job."})
        if remaining - confirmed:
            raise WorkflowConflict("Annotate returned images or confirm which images have no objects.")
        empty_returns.filter(pk__in=confirmed).update(ai_reviewed_empty=True)
        job.state = JobState.COMPLETED
        job.status = JobStatus.COMPLETED
    else:
        raise WorkflowConflict("This action is unavailable in the current job state.")
    _save_event(job, action, actor_id)


@transaction.atomic
def transition_job(job_id, action, actor_id, assignee_id=None, empty_image_ids=()):
    job = lock_job(job_id, actor_id, manager=action in TRANSITIONS or action == "accept")
    if empty_image_ids and action != "done":
        raise ValidationError({"empty_image_ids": "Use this field only when completing an AI Label job."})
    if job.mode == JobMode.AI_LABEL:
        _finish_ai_job(job, action, actor_id, assignee_id, empty_image_ids)
        return job
    if action == "done":
        raise WorkflowConflict("Manual jobs use submit and acceptance.")
    if action in TRANSITIONS:
        stage, state, next_stage, next_state = TRANSITIONS[action]
        if (job.stage, job.state) != (stage, state):
            raise WorkflowConflict("The job cannot make this transition from the current stage and state.")
        if action == "to_acceptance":
            _require_all_accepted(job)
        if action == "return_to_annotation":
            previous = job.assignment_history.filter(stage=JobStage.ANNOTATION).order_by(
                "-created_at", "-pk",
            ).first()
            if previous is None:
                raise WorkflowConflict("This job has no previous annotation assignee.")
            if assignee_id is not None and assignee_id != previous.assignee_id:
                raise ValidationError({"assignee_id": "The job returns to the previous annotation assignee."})
            assignee_id = previous.assignee_id
        if assignee_id is None:
            raise ValidationError({"assignee_id": "Choose the assignee for the next stage."})
        job.stage, job.state = next_stage, next_state
        assign_locked(job, assignee_id, actor_id)
    else:
        if assignee_id is not None:
            raise ValidationError({"assignee_id": "Supply an assignee only when moving stages."})
        _require_assignee(job, actor_id)
        if action == "start" and job.state in (JobState.NEW, JobState.REJECTED):
            if job.stage == JobStage.VALIDATION and job.state == JobState.REJECTED:
                raise WorkflowConflict("Return the rejected job to Annotation before starting again.")
            job.state = JobState.IN_PROGRESS
        elif action == "submit" and job.state in (JobState.NEW, JobState.IN_PROGRESS):
            if job.stage == JobStage.ANNOTATION:
                if job.images.filter(qc_status=QCStatus.REJECTED).exists():
                    raise WorkflowConflict("Resubmit every rejected image before submitting the job.")
                job.state = JobState.COMPLETED
            elif job.stage == JobStage.VALIDATION:
                _ensure_independent_validator(job, actor_id)
                if job.images.filter(qc_status__in=(QCStatus.PENDING, QCStatus.RESUBMITTED)).exists():
                    raise WorkflowConflict("Every pending or resubmitted image needs a QC decision.")
                job.state = (JobState.REJECTED if job.images.filter(qc_status=QCStatus.REJECTED).exists()
                             else JobState.COMPLETED)
            else:
                raise WorkflowConflict("Use accept to finish the Acceptance stage.")
        elif action == "accept" and job.stage == JobStage.ACCEPTANCE and job.state in (
            JobState.NEW, JobState.IN_PROGRESS,
        ):
            _require_all_accepted(job)
            job.state = JobState.COMPLETED
            job.status = JobStatus.COMPLETED
        else:
            raise WorkflowConflict("This action is unavailable in the current stage and state.")
    _save_event(job, action, actor_id)
    return job


@transaction.atomic
def review_image(job_id, image_id, actor_id, decision, comment="", annotation_id=None):
    job = lock_job(job_id, actor_id)
    if job.mode == JobMode.AI_LABEL:
        raise WorkflowConflict("AI Label jobs do not use manual QC.")
    _require_assignee(job, actor_id)
    image = job.images.filter(pk=image_id).first()
    if image is None:
        raise Http404
    if decision == QCStatus.RESUBMITTED:
        if (job.stage != JobStage.ANNOTATION or job.state not in EDITABLE_STATES
                or image.qc_status != QCStatus.REJECTED):
            raise WorkflowConflict("Only rejected images may be resubmitted during Annotation.")
    else:
        if job.stage != JobStage.VALIDATION or job.state not in (JobState.NEW, JobState.IN_PROGRESS):
            raise WorkflowConflict("QC decisions require an active Validation stage.")
        _ensure_independent_validator(job, actor_id)
        if image.qc_status not in (QCStatus.PENDING, QCStatus.RESUBMITTED):
            raise WorkflowConflict("Only pending or resubmitted images can be reviewed.")
        if decision == QCStatus.REJECTED and not comment.strip():
            raise ValidationError({"comment": "A QC comment is required when rejecting an image."})
    if annotation_id and not image.annotations.filter(pk=annotation_id).exists():
        raise ValidationError({"annotation_id": "The annotation is not on this image."})
    image.qc_status = decision
    image.save(update_fields=["qc_status"])
    if job.state != JobState.IN_PROGRESS:
        job.state = JobState.IN_PROGRESS
        _save_event(job, "start", actor_id)
    return ImageQCEvent.objects.create(
        job=job, image=image, status=decision, actor_id=actor_id, comment=comment, annotation_id=annotation_id,
    )
