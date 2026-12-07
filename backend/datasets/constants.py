"""Enumerations shared by the database models and the API."""


class Kind:
    OCR = "ocr"
    FACE = "face"
    values = (OCR, FACE)


class JobStatus:
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    values = (IN_PROGRESS, COMPLETED)


class BatchStatus:
    VALIDATED = "validated"
    FAILED = "failed"
    IMPORTED = "imported"


MAX_JOB_QUANTITY = 100
