"""File storage in an S3 bucket (AWS S3, Cloudflare R2, MinIO or any S3-compatible service).

Enabled with ``STORAGE_BACKEND=s3`` (see config/settings.py). Same methods as
:class:`store.objects.LocalStore`, so the rest of the code does not change.

Temporary files stay on the local disk (``STORAGE_DIR``): keys that start with one of
``local_prefixes`` (by default ``raw-images/staging/``, i.e. staged import ZIPs and chunked
uploads). A chunked upload appends bytes to its file as they arrive, which an S3 object cannot
do, and these files are deleted once the import finishes.
"""

from __future__ import annotations

import tempfile

from .objects import LocalStore, ObjectNotFound

_MISSING = {"NoSuchKey", "404", "NotFound"}
_SPOOL_BYTES = 32 * 1024 * 1024  # open(): files up to 32 MB stay in memory, bigger ones go to a temp file


def _is_missing(exc: Exception) -> bool:
    code = getattr(exc, "response", {}).get("Error", {}).get("Code")
    return str(code) in _MISSING


class S3Store:
    def __init__(self, client, bucket: str, *, local_root, prefix: str = "", local_prefixes=(),
                 endpoint: str = ""):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        self.local = LocalStore(local_root)
        self.root = self.local.root  # objects.check() writes a probe file here
        self.local_prefixes = tuple(local_prefixes)
        self.endpoint = endpoint

    # ---- helpers ----
    def _local(self, key: str) -> bool:
        return key.startswith(self.local_prefixes)

    def _k(self, key: str) -> str:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError(f"invalid key {key!r}")
        return self.prefix + key

    # ---- same interface as LocalStore ----
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        if self._local(key):
            return self.local.put(key, data, content_type)
        self.client.put_object(Bucket=self.bucket, Key=self._k(key), Body=bytes(data), ContentType=content_type)

    def get(self, key: str) -> bytes:
        if self._local(key):
            return self.local.get(key)
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self._k(key))["Body"].read()
        except Exception as exc:
            if _is_missing(exc):
                raise ObjectNotFound(key) from None
            raise

    def download(self, key: str, fileobj) -> None:
        if self._local(key):
            return self.local.download(key, fileobj)
        try:
            self.client.download_fileobj(self.bucket, self._k(key), fileobj)
        except Exception as exc:
            if _is_missing(exc):
                raise ObjectNotFound(key) from None
            raise

    def delete(self, key: str) -> None:
        if self._local(key):
            return self.local.delete(key)
        self.client.delete_object(Bucket=self.bucket, Key=self._k(key))  # no error if it does not exist

    def keys(self, prefix: str = "") -> list[str]:
        found = set(self.local.keys(prefix)) if any(
            p.startswith(prefix) or prefix.startswith(p) for p in self.local_prefixes) else set()
        paginator = self.client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=self.prefix + prefix):
            for obj in page.get("Contents", []):
                k = obj["Key"][len(self.prefix):]
                if not self._local(k):
                    found.add(k)
        return sorted(found)

    def put_file(self, key: str, fileobj, content_type: str = "application/octet-stream") -> None:
        """Streams from a file object; boto3 switches to a multipart upload for big files."""
        if self._local(key):
            return self.local.put_file(key, fileobj, content_type)
        self.client.upload_fileobj(fileobj, self.bucket, self._k(key), ExtraArgs={"ContentType": content_type})

    def open(self, key: str):
        """The object as a seekable file (zipfile needs to seek). Close it after use."""
        if self._local(key):
            return self.local.open(key)
        fh = tempfile.SpooledTemporaryFile(max_size=_SPOOL_BYTES)  # noqa: SIM115 - returned to the caller
        try:
            self.download(key, fh)
        except Exception:
            fh.close()
            raise
        fh.seek(0)
        return fh

    def size(self, key: str) -> int:
        if self._local(key):
            return self.local.size(key)
        try:
            return int(self.client.head_object(Bucket=self.bucket, Key=self._k(key))["ContentLength"])
        except Exception as exc:
            if _is_missing(exc):
                return 0
            raise

    def append(self, key: str, reader, limit: int) -> int:
        if not self._local(key):
            raise ValueError(f"append() only works for local staging files, not {key!r}")
        return self.local.append(key, reader, limit)

    def free_bytes(self) -> int | None:
        """Free space where staging files go (the bucket itself has no fixed size)."""
        return self.local.free_bytes()

    def check(self) -> None:
        self.client.head_bucket(Bucket=self.bucket)

    def describe(self) -> str:
        where = self.endpoint or "AWS S3"
        return f"s3://{self.bucket}/{self.prefix} ({where}); file tạm: {self.root}"


def build_from_settings(settings) -> S3Store:
    import boto3
    from botocore.config import Config

    from .objects import key

    if not settings.S3_BUCKET:
        raise RuntimeError("STORAGE_BACKEND=s3 cần S3_BUCKET trong .env")
    client = boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT_URL or None,
        region_name=settings.S3_REGION or None,
        aws_access_key_id=settings.S3_ACCESS_KEY_ID or None,
        aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY or None,
        config=Config(s3={"addressing_style": settings.S3_ADDRESSING_STYLE or "auto"},
                      retries={"max_attempts": 5, "mode": "standard"}),
    )
    return S3Store(client, settings.S3_BUCKET, prefix=settings.S3_PREFIX, local_root=settings.STORAGE_DIR,
                   local_prefixes=(key("images", "staging/"),), endpoint=settings.S3_ENDPOINT_URL)
