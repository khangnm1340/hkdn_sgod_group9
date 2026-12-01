"""Run "Import dataset" from the command line and print every step.

    uv run python manage.py diagnose_import <project_id> <file.zip|image.jpg> [--email you@example.com] [--format auto]

It shows which storage is used, whether the project exists and who its members
are, then validates and imports the file exactly like
POST /projects/{id}/dataset/import/ (inline, no background thread). Use it when
the web UI answers 404 / "Not found": the output says which step fails.
"""

import io
import traceback
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from datasets import repo
from datasets.models import Dataset


class Command(BaseCommand):
    help = "Import a dataset file into a project and print each step (diagnostics)."

    def add_arguments(self, parser):
        parser.add_argument("project_id")
        parser.add_argument("path")
        parser.add_argument("--email", help="user to act as (default: the project owner)")
        parser.add_argument("--format", default="auto")

    def handle(self, project_id, path, email=None, format="auto", **_):
        out = self.stdout.write
        from django.db import connection

        out(f"Database      = {connection.vendor} {connection.settings_dict.get('NAME')}")
        out(f"STORAGE_DIR   = {settings.STORAGE_DIR}  (backend {settings.STORAGE_BACKEND})")
        doc = repo.get_dataset(project_id)
        if doc is None:
            ids = [str(i) for i in Dataset.objects.values_list("id", flat=True)[:20]]
            raise CommandError(f"Project {project_id} KHÔNG có trong database này. Các project đang có: {ids}")
        out(f"Project: {doc['name']!r}, labels={[l['name'] for l in repo.project_labels(doc)]}")
        out(f"Members: {[(m['user_id'], type(m['user_id']).__name__, m['role']) for m in doc.get('members', [])]}")
        if email:
            user = User.objects.filter(email=email).first()
            if user is None:
                raise CommandError(f"Không có user {email}")
        else:
            owner = next((m["user_id"] for m in doc.get("members", []) if m["role"] == "owner"), None)
            user = User.objects.filter(pk=owner).first()
            if user is None:
                raise CommandError(f"User owner id={owner} không có trong database này.")
        out(f"Act as user id={user.id} ({type(user.id).__name__}) {user.email}")
        found = repo.dataset_for(user.id, project_id)
        out(f"dataset_for(user, project) -> {'OK' if found else 'NONE  <-- đây là lý do 404'}")
        if not found:
            return
        p = Path(path)
        data = p.read_bytes()
        name = p.name
        if p.suffix.lower() in (".jpg", ".jpeg", ".png"):
            from django.core.files.uploadedfile import SimpleUploadedFile

            from imports.views import _zip_from_loose_files
            fh, _ = _zip_from_loose_files([SimpleUploadedFile(name, data)])
            fh.seek(0)
            data, format = fh.read(), "Label Space 1.0"
        from imports import rq
        settings.REQUESTS_SYNC = True
        try:
            r = rq.enqueue_import(found, user.id, format, name, data)
        except Exception:
            out(traceback.format_exc())
            raise CommandError("enqueue_import lỗi (xem traceback ở trên)") from None
        r = rq.get_request(user.id, r["_id"])
        out(f"Request {r['_id']}: status={r['status']}  message={r['message']}")
        for e in (r.get("report") or {}).get("errors", [])[:20]:
            out(f"  ERROR [{e['location']}] {e['message']}")
        _ = io  # keep import for SimpleUploadedFile users on old Pythons
