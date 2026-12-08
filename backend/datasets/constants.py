"""Enumerations shared by the database models and the API.

There are no member roles: the project owner manages a project, and a user given a job
works on that job (see datasets.repo.is_owner / can_edit / can_review).
"""


class Kind:
    OCR = "ocr"
    FACE = "face"
    values = (OCR, FACE)


class Review:
    UNLABELED = "unlabeled"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    values = (UNLABELED, PENDING, APPROVED, REJECTED)


class Stage:
    WORKER = "worker"
    REVIEWER = "reviewer"
    values = (WORKER, REVIEWER)


class JobStatus:
    IN_PROGRESS = "in_progress"
    REJECTED = "rejected"
    COMPLETED = "completed"
    values = (IN_PROGRESS, REJECTED, COMPLETED)


class BatchStatus:
    VALIDATED = "validated"
    FAILED = "failed"
    IMPORTED = "imported"


MAX_JOB_QUANTITY = 100
