"""Small helpers shared by the data-access code (PostgreSQL via the Django ORM)."""

import uuid

from django.utils import timezone


def now():
    """Timezone-aware UTC now (what Django stores with USE_TZ=True)."""
    return timezone.now()


def new_id() -> str:
    return str(uuid.uuid4())


def as_uuid(value) -> uuid.UUID | None:
    """The UUID in ``value``, or None when it is not a valid id (callers answer 404)."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None
