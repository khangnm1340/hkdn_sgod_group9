"""Enumerations shared by the database models and the API."""


class Kind:
    OCR = "ocr"
    FACE = "face"
    values = (OCR, FACE)


class JobType:
    ANNOTATION = "annotation"
    GROUND_TRUTH = "ground_truth"
    values = (ANNOTATION, GROUND_TRUTH)


class FrameSelectionMethod:
    RANDOM = "random"
    MANUAL = "manual"
    values = (RANDOM, MANUAL)


class JobStatus:
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    values = (IN_PROGRESS, COMPLETED)



MAX_JOB_QUANTITY = 100
