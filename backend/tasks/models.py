"""No tables of its own.

Branch ``thu_create-task-local-image`` had ``Task`` and ``Image`` models here. After the
merge there is ONE task for the whole app, so this app works on the existing tables:

    Task  = datasets.models.Dataset   (table ``datasets``, shown as "Task" in the UI)
    Image = datasets.models.Media     (table ``media``; the files are in STORAGE_DIR)

See ``views.py`` for ``/api/v1/tasks/{id}/images/``.
"""
