"""Enumerations shared by the database models and the API."""


class Kind:
    OCR = "ocr"
    FACE = "face"
    values = (OCR, FACE)


class Role:
    OWNER = "owner"
    ANNOTATOR = "annotator"
    REVIEWER = "reviewer"
    values = (OWNER, ANNOTATOR, REVIEWER)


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
