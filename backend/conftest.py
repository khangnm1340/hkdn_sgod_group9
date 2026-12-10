"""Every test keeps files in memory (STORAGE_BACKEND=memory) and runs background work inline.

The database is Django's normal test database (created from DATABASE_URL:
PostgreSQL, or SQLite if DATABASE_URL=sqlite:///…).
"""

import pytest
from django.test import override_settings


@pytest.fixture(autouse=True)
def memory_storage():
    from store import objects

    with override_settings(STORAGE_BACKEND="memory", REQUESTS_SYNC=True):
        objects.reset()
        yield
    objects.reset()
