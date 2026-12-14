"""Enumerations shared by the database models and the API."""


class Kind:
    OCR = "ocr"
    FACE = "face"
    values = (OCR, FACE)


class JobStatus:
    IN_PROGRESS = "in_progress"
    REJECTED = "rejected"
    COMPLETED = "completed"
    values = (IN_PROGRESS, REJECTED, COMPLETED)



MAX_JOB_QUANTITY = 100
