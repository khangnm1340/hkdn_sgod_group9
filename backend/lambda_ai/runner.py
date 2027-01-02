"""Background Auto-Annotation runner using ThreadPoolExecutor (modeled on imports/rq.py)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.conf import settings
from django.db import connections, transaction

from datasets.models import AILabelTag, Image
from datasets.repo import image_list
from lambda_ai.adapters import normalize_to_sample_json, save_auto_annotations
from lambda_ai.client import NuclioClient
from lambda_ai.models import LambdaRequest
from store.objects import get_store, key_of

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lambda-ai")


def enqueue_auto_annotation(request_id: str, user_id: int | None = None, sync: bool = False) -> None:
    """Schedule Auto-Annotation job after DB commit (or run synchronously in tests)."""
    if sync or getattr(settings, "REQUESTS_SYNC", False):
        _run_auto_annotation(request_id, user_id=user_id, in_thread=False)
    else:
        transaction.on_commit(lambda: _pool.submit(_run_auto_annotation, request_id, user_id, True))


def _run_auto_annotation(request_id: str, user_id: int | None = None, in_thread: bool = False) -> None:
    if in_thread:
        connections.close_all()
    try:
        req = LambdaRequest.objects.get(id=request_id)
    except LambdaRequest.DoesNotExist:
        return

    if req.status == LambdaRequest.STATUS_CANCELLED:
        return

    images = image_list(str(req.task_id))
    total = len(images)
    req.status = LambdaRequest.STATUS_STARTED
    req.total_images = total
    req.processed_images = 0
    req.progress = 0.0 if total > 0 else 1.0
    req.save(update_fields=["status", "total_images", "processed_images", "progress", "updated_at"])

    if total == 0:
        req.status = LambdaRequest.STATUS_FINISHED
        req.metrics = {
            "total_time_sec": 0.0,
            "avg_time_per_image_sec": 0.0,
            "eta_sec": 0.0,
            "avg_vram_mb": 0.0,
            "peak_vram_mb": 0.0,
            "total_vram_mb": 0.0,
            "avg_ram_mb": 0.0,
            "peak_ram_mb": 0.0,
            "total_ram_mb": 0.0,
        }
        req.save(update_fields=["status", "metrics", "updated_at"])
        return

    client = NuclioClient()
    store = get_store()
    t_start = time.perf_counter()

    ram_samples: list[float] = []
    vram_samples: list[float] = []
    all_results: list[dict] = []

    try:
        for idx, img in enumerate(images, start=1):
            # Check cancellation flag before each image
            req.refresh_from_db(fields=["status"])
            if req.status == LambdaRequest.STATUS_CANCELLED:
                return

            img_bytes = store.get(key_of(img["storage"]))
            raw_res = client.invoke_function(req.function_id, img_bytes)

            raw_anns = raw_res.get("annotations", [])
            m = raw_res.get("metrics", {})
            ram_mb = float(m.get("ram_mb", 0.0) or 0.0)
            vram_mb = float(m.get("vram_mb", 0.0) or 0.0)
            ram_samples.append(ram_mb)
            vram_samples.append(vram_mb)

            normalized = normalize_to_sample_json(
                raw_anns,
                img.get("original_filename", f"{img['_id']}.jpg"),
                int(img.get("width", 0)),
                int(img.get("height", 0)),
            )
            low_conf_count = sum(
                Decimal(str(item.get("confidence", 0.0))) < Decimal("0.90")
                for item in normalized
            )
            ai_tag = (
                AILabelTag.RETURN
                if (not normalized or low_conf_count * 10 > len(normalized))
                else AILabelTag.CORRECT
            )
            Image.objects.filter(pk=img["_id"]).update(ai_tag=ai_tag)

            save_user_id = user_id or img.get("uploaded_by")
            if save_user_id:
                save_auto_annotations(str(req.task_id), img, normalized, int(save_user_id), mode="replace")

            all_results.extend(normalized)

            elapsed = time.perf_counter() - t_start
            avg_sec = elapsed / idx
            eta_sec = avg_sec * (total - idx)

            req.processed_images = idx
            req.progress = round(idx / total, 4)
            req.metrics = {
                "total_time_sec": round(elapsed, 3),
                "avg_time_per_image_sec": round(avg_sec, 3),
                "eta_sec": round(eta_sec, 3),
                "avg_vram_mb": round(sum(vram_samples) / len(vram_samples), 2),
                "peak_vram_mb": round(max(vram_samples), 2),
                "total_vram_mb": round(sum(vram_samples), 2),
                "avg_ram_mb": round(sum(ram_samples) / len(ram_samples), 2),
                "peak_ram_mb": round(max(ram_samples), 2),
                "total_ram_mb": round(sum(ram_samples), 2),
            }
            req.results = all_results
            req.save(update_fields=["processed_images", "progress", "metrics", "results", "updated_at"])

        req.status = LambdaRequest.STATUS_FINISHED
        req.save(update_fields=["status", "updated_at"])
    except Exception as exc:
        req.status = LambdaRequest.STATUS_FAILED
        req.error = str(exc)
        req.save(update_fields=["status", "error", "updated_at"])
    finally:
        if in_thread:
            connections.close_all()
