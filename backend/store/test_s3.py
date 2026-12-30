"""S3Store against an in-memory fake of the boto3 client (no network, no bucket needed)."""

import io

import pytest

from store.objects import ObjectNotFound
from store.s3 import S3Store


class _Err(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[Key] = (bytes(Body), ContentType)

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise _Err("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key][0])}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise _Err("404")
        return {"ContentLength": len(self.objects[Key][0])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def upload_fileobj(self, fileobj, Bucket, Key, ExtraArgs=None):
        self.objects[Key] = (fileobj.read(), (ExtraArgs or {}).get("ContentType"))

    def download_fileobj(self, Bucket, Key, fileobj):
        if Key not in self.objects:
            raise _Err("404")
        fileobj.write(self.objects[Key][0])

    def head_bucket(self, Bucket):
        return {}

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        objects = self.objects

        class P:
            def paginate(self, Bucket, Prefix):
                keys = sorted(k for k in objects if k.startswith(Prefix))
                for i in range(0, len(keys), 2):  # 2 per page to exercise paging
                    yield {"Contents": [{"Key": k} for k in keys[i:i + 2]]}
        return P()


@pytest.fixture
def store(tmp_path):
    return S3Store(FakeS3(), "bucket", prefix="labelspace", local_root=tmp_path,
                   local_prefixes=("raw-images/staging/",))


def test_put_get_size_delete(store):
    store.put("raw-images/t1/a.jpg", b"abc", "image/jpeg")
    assert store.client.objects["labelspace/raw-images/t1/a.jpg"] == (b"abc", "image/jpeg")
    assert store.get("raw-images/t1/a.jpg") == b"abc"
    assert store.size("raw-images/t1/a.jpg") == 3
    store.delete("raw-images/t1/a.jpg")
    assert store.size("raw-images/t1/a.jpg") == 0
    with pytest.raises(ObjectNotFound):
        store.get("raw-images/t1/a.jpg")
    store.delete("raw-images/t1/a.jpg")  # deleting twice is fine


def test_open_is_seekable_and_streams(store):
    store.put_file("exports/r1.zip", io.BytesIO(b"PK" + b"x" * 100), "application/zip")
    with store.open("exports/r1.zip") as fh:
        fh.seek(2)
        assert fh.read(3) == b"xxx"
    buf = io.BytesIO()
    store.download("exports/r1.zip", buf)
    assert len(buf.getvalue()) == 102
    with pytest.raises(ObjectNotFound):
        store.open("exports/missing.zip")


def test_staging_stays_local_and_append_works(store, tmp_path):
    k = "raw-images/staging/uploads/u1.upload"
    assert store.append(k, io.BytesIO(b"hello world"), 5) == 5
    assert store.append(k, io.BytesIO(b" again"), 100) == 6
    assert store.get(k) == b"hello again"
    assert (tmp_path / k).exists()
    assert not store.client.objects  # nothing went to the bucket
    with pytest.raises(ValueError):
        store.append("raw-images/t1/a.jpg", io.BytesIO(b"x"), 1)


def test_keys_merges_bucket_and_local(store):
    for name in ("a", "b", "c"):
        store.put(f"raw-images/t1/{name}.jpg", b"1")
    store.put("annotations/t1/a.json", b"{}")
    store.put("raw-images/staging/r1.zip", b"zip")
    assert store.keys("raw-images/t1/") == ["raw-images/t1/a.jpg", "raw-images/t1/b.jpg", "raw-images/t1/c.jpg"]
    assert "raw-images/staging/r1.zip" in store.keys("raw-images/")
    assert store.keys("annotations/") == ["annotations/t1/a.json"]


def test_rejects_bad_keys(store):
    with pytest.raises(ValueError):
        store.put("../etc/passwd", b"x")
    with pytest.raises(ValueError):
        store.get("/abs")
