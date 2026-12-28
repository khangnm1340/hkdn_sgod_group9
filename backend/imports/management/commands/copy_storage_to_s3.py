"""Copy the files of the local storage folder (STORAGE_DIR) to the S3 bucket.

Run once when switching an existing server to STORAGE_BACKEND=s3. The database keeps the same
keys (raw-images/<task_id>/<image_id>.jpg ...), so nothing else changes. Staging files and
unfinished ``.part`` files are skipped. Files already in the bucket with the same size are
skipped too, so the command can be run again after an interruption.

    python manage.py copy_storage_to_s3 --dry-run
    python manage.py copy_storage_to_s3
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from store.objects import LocalStore, key
from store.s3 import build_from_settings


class Command(BaseCommand):
    help = "Copy files from STORAGE_DIR to the S3 bucket configured by S3_* settings."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="only list what would be copied")
        parser.add_argument("--source", default=settings.STORAGE_DIR, help="local folder (default STORAGE_DIR)")

    def handle(self, *args, dry_run=False, source=None, **opts):
        try:
            s3 = build_from_settings(settings)
            s3.check()
        except Exception as exc:
            raise CommandError(f"Không kết nối được bucket: {type(exc).__name__}: {exc}") from exc
        local = LocalStore(source)
        staging = key("images", "staging/")
        copied = skipped = failed = 0
        total_bytes = 0
        for k in local.keys():  # noqa: SIM118 - LocalStore.keys(), not a dict
            if k.startswith((staging, ".write-test")) or k.endswith(".part"):
                continue
            n = local.size(k)
            if s3.size(k) == n and n > 0:
                skipped += 1
                continue
            if dry_run:
                self.stdout.write(f"sẽ copy {k} ({n} bytes)")
                copied += 1
                total_bytes += n
                continue
            try:
                with local.open(k) as fh:
                    s3.put_file(k, fh, _content_type(k))
                copied += 1
                total_bytes += n
            except Exception as exc:  # noqa: BLE001 - report the file and go on with the next one
                failed += 1
                self.stderr.write(f"LỖI {k}: {type(exc).__name__}: {exc}")
        verb = "Sẽ copy" if dry_run else "Đã copy"
        self.stdout.write(f"{verb} {copied} file ({total_bytes / 1e6:.1f} MB), bỏ qua {skipped} file đã có, "
                          f"lỗi {failed} file. Đích: {s3.describe()}")
        if failed:
            raise CommandError(f"{failed} file chưa copy được, chạy lại lệnh để thử tiếp.")


def _content_type(k: str) -> str:
    k = k.lower()
    if k.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if k.endswith(".png"):
        return "image/png"
    if k.endswith(".json"):
        return "application/json"
    if k.endswith(".zip"):
        return "application/zip"
    return "application/octet-stream"
