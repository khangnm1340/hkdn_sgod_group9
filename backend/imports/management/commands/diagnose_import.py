"""Run "Import dataset" from the command line and print every step.

    uv run python manage.py diagnose_import <task_id> <file.zip|image.jpg> [--email you@example.com] [--format auto]

It shows which storage is used, whether the task exists and who created it,
then validates and imports the file using the background request workflow
(inline, no background thread).

Use it when the web UI answers 404 / "Not found":
the output says which step fails.
"""

import traceback
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from datasets import repo
from datasets.models import Task


class Command(BaseCommand):

    help = "Import a dataset file into a task and print each step (diagnostics)."

    def add_arguments(self, parser):

        parser.add_argument("task_id")
        parser.add_argument("path")

        parser.add_argument(
            "--email",
            help="user to act as (default: the task owner)"
        )

        parser.add_argument(
            "--format",
            default="auto"
        )

    def handle(self, task_id, path, email=None, format="auto", **_):

        out = self.stdout.write

        from django.db import connection

        out(
            f"Database      = {connection.vendor} "
            f"{connection.settings_dict.get('NAME')}"
        )

        out(
            f"STORAGE_DIR   = {settings.STORAGE_DIR} "
            f"(backend {settings.STORAGE_BACKEND})"
        )

        # 1. Find task

        doc = repo.get_task(task_id)

        if doc is None:

            ids = [
                str(i)
                for i in Task.objects.values_list(
                    "id",
                    flat=True
                )[:20]
            ]

            raise CommandError(
                f"Task {task_id} KHÔNG có trong database này. "
                f"Các task đang có: {ids}"
            )

        out(
            f"Task: {doc['name']!r}, "
            f"creator id={doc['created_by']}"
        )

        # 2. Find user

        if email:

            user = get_user_model().objects.filter(
                email=email
            ).first()

            if user is None:
                raise CommandError(
                    f"Không có user {email}"
                )

        else:

            owner = doc["created_by"]

            user = get_user_model().objects.filter(
                pk=owner
            ).first()

            if user is None:
                raise CommandError(
                    f"User owner id={owner} "
                    "không có trong database này."
                )

        out(
            f"Act as user id={user.id} "
            f"({type(user.id).__name__}) {user.email}"
        )

        # 3. Check task permission

        found = (
            repo.task_for(user.id, task_id)
            if repo.is_creator(doc, user.id)
            else None
        )

        out(
            f"task_for(user, task) -> "
            f"{'OK' if found else 'NONE  <-- đây là lý do 404'}"
        )

        if not found:
            return

        # 4. Read input file

        p = Path(path)

        data = p.read_bytes()

        name = p.name

        # 5. Convert a single image into a ZIP archive

        if p.suffix.lower() in (".jpg", ".jpeg", ".png"):

            from django.core.files.uploadedfile import SimpleUploadedFile
            from imports.views import _zip_from_loose_files

            fh, _ = _zip_from_loose_files([
                SimpleUploadedFile(name, data)
            ])

            try:

                fh.seek(0)

                data = fh.read()

                format = "Label Space 1.0"

            finally:

                fh.close()

        # 6. Execute background import synchronously

        from imports import rq

        previous_requests_sync = settings.REQUESTS_SYNC

        settings.REQUESTS_SYNC = True

        try:

            r = rq.enqueue_import(
                found,
                user.id,
                format,
                name,
                data
            )

        except Exception:

            out(traceback.format_exc())

            raise CommandError(
                "enqueue_import lỗi (xem traceback ở trên)"
            ) from None

        finally:

            settings.REQUESTS_SYNC = previous_requests_sync

        # 7. Get import result

        r = rq.get_request(
            user.id,
            r["_id"]
        )

        out(
            f"Request {r['_id']}: "
            f"status={r['status']}  "
            f"message={r['message']}"
        )

        # 8. Print validation errors

        for e in (r.get("report") or {}).get("errors", [])[:20]:

            out(
                f"  ERROR [{e['location']}] "
                f"{e['message']}"
            )