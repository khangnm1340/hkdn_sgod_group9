"""Storage layer.

* Database: PostgreSQL through the Django ORM (models in datasets/, annotations/, imports/).
* Files: a local folder (settings.STORAGE_DIR, default backend/storage/), see :mod:`store.objects`.
* :mod:`store.db` - small helpers (UTC now, new ids).
"""
