"""Ghi kết quả import vào database: file ảnh -> storage, rồi Image + Annotation trong MỘT transaction."""

from __future__ import annotations

import hashlib
import uuid

from django.conf import settings
from django.db import transaction
from django.db.models import Max

from annotations.geometry import RECTANGLE
from annotations.models import Annotation
from datasets.models import Dataset, Image
from tasks.models import Task

from . import services
from .constants import Kind
from .storage import delete_quietly, get_store


def create_task(name: str, description: str, user) -> Task:
    """Task mới (kèm Dataset chứa ảnh) do ``user`` sở hữu."""
    with transaction.atomic():
        dataset = Dataset.objects.create(name=name[:150], description=description, created_by=user)
        return Task.objects.create(dataset=dataset, owner=user, name=name[:256])


def import_into_task(zf, analysis: services.Analysis, task: Task, user) -> dict:
    """Thêm ảnh + nhãn đã kiểm tra (``analysis.ok``) vào ``task``.

    Ảnh mới nhận ordinal nối tiếp (0, 1, 2…). Lỗi ở bất kỳ bước nào: không ghi dòng nào
    vào database và xóa các file đã ghi. Trả về {"images": n, "annotations": m}.
    """
    store = get_store()
    written: list[str] = []
    try:
        with transaction.atomic():
            Task.objects.select_for_update().get(pk=task.pk)  # hai lần import cùng lúc không trùng ordinal
            last = Image.objects.filter(task=task).aggregate(m=Max("ordinal"))["m"]
            start = 0 if last is None else last + 1
            by_path: dict[str, Image] = {}
            for i, plan in enumerate(analysis.images):
                data = services._read_bounded(zf, zf.getinfo(plan.entry or plan.path), settings.IMPORT_MAX_IMAGE_BYTES)
                if data is None or hashlib.sha256(data).hexdigest() != plan.sha256:
                    raise ValueError(f"Ảnh {plan.path} đã thay đổi sau khi kiểm tra.")
                image_id = uuid.uuid4()
                key = store.put(f"tasks/{task.pk}/images/{image_id}{services._ext(plan.mime_type)}", data)
                written.append(key)
                by_path[plan.path] = Image.objects.create(
                    id=image_id, dataset_id=task.dataset_id, task=task, original_filename=plan.filename[:255],
                    relative_path=key, width=plan.width, height=plan.height, ordinal=start + i,
                    size=plan.size_bytes, checksum=plan.sha256,
                )
            Annotation.objects.bulk_create([
                Annotation(
                    image=by_path[a.image_path], kind=a.kind, shape=RECTANGLE,
                    points=[[float(a.x1), float(a.y1)], [float(a.x2), float(a.y2)]],
                    transcription=a.transcription if a.kind == Kind.OCR else None, created_by=user,
                )
                for a in analysis.annotations
            ])
            if analysis.images:
                Task.objects.filter(pk=task.pk).update(status=Task.Status.READY)
    except Exception:
        delete_quietly(written)
        raise
    return {"images": len(analysis.images), "annotations": len(analysis.annotations)}
