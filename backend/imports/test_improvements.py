"""Improvements modelled on CVAT:

1. work lost on a backend restart fails at once (not after 4 hours);
2. ICDAR Localization 1.0 (OCR) and WiderFace 1.0 (face) import/export;
3. cancel a queued or running request;
4. an export of an unchanged task reuses the finished ZIP.
"""

import io
import zipfile
from datetime import timedelta
from urllib.parse import quote

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User
from datasets import repo
from store.db import now

from . import rq
from .models import BackgroundRequest
from .test_task_dataset import face_zip
from .tests import png_bytes


def raw_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def icdar_zip() -> bytes:
    return raw_zip({
        "images/default/a.png": png_bytes(100, 80),
        "text_localization/default/gt_a.txt": (
            '1,2,40,20,"Xin chào, bạn"\n'          # ICDAR 2013: box + quoted text with a comma
            "50,10,90,10,90,30,50,30,HELLO\n"       # ICDAR 2015: 4 corners + text
        ),
    })


def wider_zip() -> bytes:
    return raw_zip({
        "WIDER_train/images/0--Parade/p1.png": png_bytes(120, 90),
        "WIDER_train/images/0--Parade/p2.png": png_bytes(60, 60),
        "wider_face_split/wider_face_train_bbx_gt.txt": (
            "0--Parade/p1.png\n2\n"
            "10 12 30 40 0 0 0 0 0 0\n"
            "60 5 0 10 0 0 0 0 0 0\n"   # zero width: skipped with a warning
            "0--Parade/p2.png\n0\n0 0 0 0 0 0 0 0 0 0\n"
        ),
        "wider_face_split/wider_face_train.txt": "0--Parade/p1.png\n0--Parade/p2.png\n",
    })


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner@example.com", "pw-12345-x")
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def task(self, name="P"):
        return self.client.post(reverse("task-list"), {"name": name}, format="json").json()["id"]

    def upload(self, pid, data, fmt):
        f = io.BytesIO(data)
        f.name = "data.zip"
        r = self.client.post(f"{reverse('task-dataset-import', args=[pid])}?format={quote(fmt)}",
                             {"file": f}, format="multipart")
        self.assertEqual(r.status_code, 202, r.content)
        return self.client.get(reverse("request-detail", args=[r.json()["rq_id"]])).json()

    def export(self, pid, fmt, save_images=True):
        r = self.client.post(f"{reverse('task-dataset-export', args=[pid])}"
                             f"?format={quote(fmt)}&save_images={'true' if save_images else 'false'}")
        self.assertIn(r.status_code, (200, 202), r.content)
        return r

    def download(self, rq_id) -> zipfile.ZipFile:
        st = self.client.get(reverse("request-detail", args=[rq_id])).json()
        self.assertEqual(st["status"], "finished", st)
        dl = self.client.get(st["result_url"])
        return zipfile.ZipFile(io.BytesIO(b"".join(dl.streaming_content)))


# ------------------------------------------------------------------ 2. formats


class IcdarTests(Base):
    def test_import_maps_text_to_ocr_kind(self):
        pid = self.task()
        st = self.upload(pid, icdar_zip(), "ICDAR Localization 1.0")
        self.assertEqual(st["status"], "finished", st)
        anns = repo.annotations_for([m["_id"] for m in repo.media_list(pid)])
        self.assertEqual(sorted(a["transcription"] for a in anns), ["HELLO", "Xin chào, bạn"])
        self.assertEqual({a["kind"] for a in anns}, {"ocr"})
        box = next(a for a in anns if a["transcription"] == "HELLO")
        self.assertEqual((box["x1"], box["y1"], box["x2"], box["y2"]), (50, 10, 90, 30))

    def test_auto_detect_icdar_format(self):
        pid = self.task(name="Empty")
        st = self.upload(pid, icdar_zip(), "auto")
        self.assertEqual((st["status"], st["report"]["format"]), ("finished", "ICDAR Localization 1.0"), st)
        self.assertNotIn("labels", self.client.get(reverse("task-detail", args=[pid])).json())

    def test_bad_line_fails_without_writing(self):
        pid = self.task()
        data = raw_zip({"a.png": png_bytes(), "gt_a.txt": "1,2,oops\n"})
        st = self.upload(pid, data, "ICDAR Localization 1.0")
        self.assertEqual(st["status"], "failed")
        self.assertEqual(st["report"]["errors"][0]["code"], "invalid_line")
        self.assertEqual(repo.count_media(pid), 0)

    def test_export_roundtrip(self):
        pid = self.task()
        self.upload(pid, icdar_zip(), "ICDAR Localization 1.0")
        with self.download(self.export(pid, "ICDAR Localization 1.0").json()["rq_id"]) as zf:
            gts = [n for n in zf.namelist() if n.startswith("text_localization/default/gt_")]
            self.assertEqual(len(gts), 1)
            text = zf.read(gts[0]).decode()
            self.assertIn('"Xin chào, bạn"', text)
            data = raw_zip({n: zf.read(n) for n in zf.namelist()})
        pid2 = self.task(name="Copy")
        self.assertEqual(self.upload(pid2, data, "auto")["status"], "finished")
        self.assertEqual(len(repo.annotations_for([m["_id"] for m in repo.media_list(pid2)])), 2)


class WiderFaceTests(Base):
    def test_import(self):
        pid = self.task()
        st = self.upload(pid, wider_zip(), "auto")
        self.assertEqual((st["status"], st["report"]["format"]), ("finished", "WiderFace 1.0"), st)
        self.assertEqual(repo.count_media(pid), 2)
        anns = repo.annotations_for([m["_id"] for m in repo.media_list(pid)])
        self.assertEqual(len(anns), 1)
        self.assertEqual((anns[0]["kind"], anns[0]["x1"], anns[0]["y1"], anns[0]["x2"], anns[0]["y2"]),
                         ("face", 10, 12, 40, 52))
        self.assertEqual(st["report"]["warnings"][0]["code"], "skipped_boxes")

    def test_export_roundtrip(self):
        pid = self.task()
        self.upload(pid, wider_zip(), "WiderFace 1.0")
        with self.download(self.export(pid, "WiderFace 1.0").json()["rq_id"]) as zf:
            gt = zf.read("wider_face_split/wider_face_train_bbx_gt.txt").decode().splitlines()
            self.assertIn("10 12 30 40 0 0 0 0 0 0", gt)
            self.assertIn("0 0 0 0 0 0 0 0 0 0", gt)  # the image without faces
            data = raw_zip({n: zf.read(n) for n in zf.namelist()})
        pid2 = self.task(name="Copy")
        self.assertEqual(self.upload(pid2, data, "auto")["status"], "finished")
        self.assertEqual(repo.count_media(pid2), 2)


# ------------------------------------------------------------------ 1. restart, 3. cancel


class RequestControlTests(Base):
    def queued(self, pid, **extra):
        t = now()
        return BackgroundRequest.objects.create(owner=self.user, status=extra.pop("status", "queued"),
                                                op_type="import:dataset", task_id=pid, format="auto",
                                                created_date=extra.pop("created", t),
                                                expiry_date=t + timedelta(hours=1), **extra)

    def test_cancel_queued(self):
        pid = self.task()
        r = self.queued(pid)
        res = self.client.post(reverse("request-cancel", args=[r.id]))
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["status"], res.json()["message"]), ("failed", rq.CANCELLED_MESSAGE))
        self.assertFalse(res.json()["cancellable"])
        # already over: 409; someone else's: 404
        self.assertEqual(self.client.post(reverse("request-cancel", args=[r.id])).status_code, 409)
        other = APIClient()
        other.force_authenticate(User.objects.create_user("x@example.com", "pw-12345-x"))
        self.assertEqual(other.post(reverse("request-cancel", args=[self.queued(pid).id])).status_code, 404)

    def test_cancelled_request_never_runs(self):
        pid = self.task()
        r = self.queued(pid)
        self.client.post(reverse("request-cancel", args=[r.id]))
        rq.run_import(str(r.id))  # a worker picking it up afterwards does nothing
        r.refresh_from_db()
        self.assertEqual((r.status, r.message), ("failed", rq.CANCELLED_MESSAGE))

    def test_running_request_stops_at_next_progress_step(self):
        pid = self.task()
        r = self.queued(pid, status="started")
        set_progress = rq._progress_setter(str(r.id), 0.3, 0.9)
        set_progress(0.1)
        self.client.post(reverse("request-cancel", args=[r.id]))
        with self.assertRaises(rq.RequestCancelled):
            set_progress(0.9)

    @override_settings(REQUESTS_SYNC=False)
    def test_work_lost_on_restart_fails_at_once(self):
        pid = self.task()
        old = self.queued(pid, status="started", created=now() - timedelta(minutes=2))
        rq._BOOT, rq._boot_checked = now() - timedelta(minutes=1), False
        try:
            st = self.client.get(reverse("request-detail", args=[old.id])).json()
        finally:
            rq._boot_checked = True
        self.assertEqual(st["status"], "failed")
        self.assertIn("khởi động lại", st["message"])


# ------------------------------------------------------------------ 4. export reuse


class ExportReuseTests(Base):
    def test_unchanged_task_reuses_finished_export(self):
        pid = self.task()
        self.upload(pid, face_zip(), "Label Space 1.0")
        first = self.export(pid, "COCO 1.0")
        self.assertEqual(first.status_code, 202)
        again = self.export(pid, "COCO 1.0")
        self.assertEqual((again.status_code, again.json()["rq_id"], again.json()["reused"]),
                         (200, first.json()["rq_id"], True))
        # other options: a new export
        self.assertEqual(self.export(pid, "COCO 1.0", save_images=False).status_code, 202)
        # the task changed: a new export
        repo.touch(pid)
        changed = self.export(pid, "COCO 1.0")
        self.assertEqual(changed.status_code, 202)
        self.assertNotEqual(changed.json()["rq_id"], first.json()["rq_id"])

    @override_settings(EXPORT_REUSE=False)
    def test_reuse_can_be_turned_off(self):
        pid = self.task()
        self.upload(pid, face_zip(), "Label Space 1.0")
        self.export(pid, "COCO 1.0")
        self.assertEqual(self.export(pid, "COCO 1.0").status_code, 202)


class CvatMvpTests(Base):
    def test_roundtrip_preserves_rectangles_polygons_and_ocr(self):
        task_id = self.task()
        xml = """<annotations><version>1.1</version>
        <image id="0" name="a.png" width="100" height="80">
          <box label="face" xtl="1" ytl="2" xbr="21" ybr="22"/>
          <polygon label="ocr" points="10,12;40.12345,12;20,25">
            <attribute name="transcription"> biển &amp; số </attribute>
          </polygon>
        </image></annotations>"""
        archive = raw_zip({"images/a.png": png_bytes(), "annotations.xml": xml})
        result = self.upload(task_id, archive, "auto")
        self.assertEqual(result["status"], "finished", result)
        response = self.export(task_id, "CVAT 1.1")
        with self.download(response.json()["rq_id"]) as zf:
            exported = raw_zip({n: zf.read(n) for n in zf.namelist()})
        copy_id = self.task(name="Copy")
        result = self.upload(copy_id, exported, "CVAT 1.1")
        self.assertEqual(result["status"], "finished", result)
        annotations = {a["kind"]: a for a in repo.annotations_for([m["_id"] for m in repo.media_list(copy_id)])}
        self.assertEqual(annotations["face"]["points"], [[1, 2], [21, 22]])
        self.assertEqual(annotations["ocr"]["shape_type"], "polygon")
        self.assertEqual(annotations["ocr"]["points"], [[10, 12], [40.12345, 12], [20, 25]])
        self.assertEqual(annotations["ocr"]["transcription"], " biển & số ")

        job = self.client.post(reverse("job-list"), {"dataset": task_id, "assignee": self.user.id, "quantity": 1},
                               format="json")
        self.assertEqual(job.status_code, 201, job.content)
        job_url = reverse("job-dataset-export", args=[job.json()["id"]])
        response = self.client.post(job_url, query_params={"format": "CVAT 1.1", "save_images": "false"})
        self.assertEqual(response.status_code, 202, response.content)
        with self.download(response.json()["rq_id"]) as zf:
            self.assertEqual(zf.namelist(), ["annotations.xml"])
            result_zip = raw_zip({"annotations.xml": zf.read("annotations.xml")})
        import_url = reverse("job-annotations-import", args=[job.json()["id"]])
        for mode, expected in [("merge", (0, 2)), ("replace", (2, 0))]:
            file = io.BytesIO(result_zip)
            file.name = "annotations.zip"
            result = self.client.post(import_url, {"file": file, "mode": mode}, format="multipart").json()
            self.assertEqual(result["status"], "imported", result)
            self.assertEqual((result["added"], result["skipped_duplicates"]), expected)
