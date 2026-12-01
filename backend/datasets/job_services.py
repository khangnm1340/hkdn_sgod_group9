"""Business rules for jobs: creating one and keeping its status in sync (PostgreSQL)."""

from django.db import transaction

from store.db import now

from . import repo
from .constants import JobStatus, Review, Role
from .models import Dataset, Job, Media


class NotEnoughImages(Exception):
    """Raised when a job asks for more images than are still unassigned."""

    def __init__(self, free: int):
        super().__init__(f"only {free} unassigned images")
        self.free = free


def create_job(dataset: dict, creator_id: int, assignee_id: int, stage: str, status: str, quantity: int) -> dict:
    """Create a job and assign the oldest ``quantity`` unassigned images to it.

    Runs in one transaction and locks the project row first, so two jobs
    created at the same moment are serialized and never receive the same
    image. The assignee becomes an annotator of the dataset if not a member.
    """
    dataset_id = dataset["_id"]
    with transaction.atomic():
        ds = Dataset.objects.select_for_update().get(pk=dataset_id)
        free_ids = list(Media.objects.filter(dataset_id=dataset_id, job__isnull=True)
                        .order_by("order", "id").values_list("id", flat=True)[:quantity])
        if len(free_ids) < quantity:
            raise NotEnoughImages(repo.count_media(dataset_id, unassigned=True))
        t = now()
        ds.job_seq += 1
        ds.updated_at = t
        ds.save(update_fields=["job_seq", "updated_at"])
        job = Job.objects.create(dataset_id=dataset_id, seq=ds.job_seq, assignee_id=assignee_id, stage=stage,
                                 status=status, quantity=quantity, created_by_id=creator_id,
                                 created_at=t, updated_at=t)
        Media.objects.filter(pk__in=free_ids).update(job=job)
        repo.add_member(dataset_id, assignee_id, Role.ANNOTATOR, creator_id)
    return repo.job_doc(job)


def refresh_job_status(job_id: str | None) -> None:
    """Completed when every image is approved; back to in progress if that stops being true."""
    if not job_id:
        return
    job = Job.objects.filter(pk=job_id).first()
    if job is None:
        return
    total = Media.objects.filter(job_id=job_id).count()
    approved = Media.objects.filter(job_id=job_id, review_status=Review.APPROVED).count()
    if total and approved == total:
        new = JobStatus.COMPLETED
    elif job.status == JobStatus.COMPLETED:
        new = JobStatus.IN_PROGRESS
    else:
        new = job.status
    if new != job.status:
        repo.update_job(job_id, status=new)
