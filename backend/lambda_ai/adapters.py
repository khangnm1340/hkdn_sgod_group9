"""Adapters for normalizing AI model outputs to Sample JSON and saving to PostgreSQL."""

from __future__ import annotations

from typing import Any

from django.db import transaction

from annotations.geometry import GeometryError, POLYGON, RECTANGLE, validate_shape
from datasets.constants import Kind
from datasets.repo import (
    delete_annotations,
    insert_annotations,
    new_annotation_doc,
    r3,
    touch,
)
from imports.services import write_annotation_snapshots


def compute_bbox(points: list[list[float]]) -> list[float]:
    """Compute [x, y, width, height] from polygon or rectangle points."""
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    return [r3(min_x), r3(min_y), r3(max_x - min_x), r3(max_y - min_y)]


def clamp_points(points: list[list[float]], width: int, height: int) -> list[list[float]]:
    """Clamp point coordinates to [0, width] and [0, height]."""
    clamped: list[list[float]] = []
    for pt in points:
        x = max(0.0, min(float(width), float(pt[0])))
        y = max(0.0, min(float(height), float(pt[1])))
        clamped.append([r3(x), r3(y)])
    return clamped


def normalize_to_sample_json(
    raw_items: list[dict[str, Any]],
    image_file_name: str,
    width: int,
    height: int,
) -> list[dict[str, Any]]:
    """Normalize raw AI inference items into the project's Sample JSON format."""
    normalized: list[dict[str, Any]] = []
    idx = 1

    for item in raw_items:
        kind = str(item.get("kind", Kind.OCR)).lower()
        if kind not in Kind.values:
            kind = Kind.OCR

        shape = str(item.get("shape") or item.get("shape_type") or RECTANGLE).lower()
        if shape not in (RECTANGLE, POLYGON):
            shape = RECTANGLE

        raw_points = item.get("points") or []
        if not raw_points:
            continue

        points = clamp_points(raw_points, width, height)
        try:
            validate_shape(shape, points, width, height)
        except GeometryError:
            continue

        transcription = item.get("transcription")
        if kind == Kind.FACE:
            transcription = None
        else:
            transcription = str(transcription) if transcription is not None else ""

        raw_conf = item.get("confidence", 1.0)
        try:
            confidence = float(raw_conf)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = round(max(0.0, min(1.0, confidence)), 4)

        normalized.append(
            {
                "id": f"annotation-{idx:03d}",
                "image_file_name": image_file_name,
                "kind": kind,
                "shape": shape,
                "points": points,
                "bbox": compute_bbox(points),
                "transcription": transcription,
                "confidence": confidence,
            }
        )
        idx += 1

    return normalized


def save_auto_annotations(
    task_id: str,
    image: dict[str, Any],
    normalized_items: list[dict[str, Any]],
    user_id: int,
    mode: str = "replace",
) -> int:
    """Persist normalized AI annotations to PostgreSQL and write JSON snapshot."""
    image_id = str(image["_id"])
    with transaction.atomic():
        if mode == "replace":
            delete_annotations([image_id])

        docs = []
        for idx, item in enumerate(normalized_items, start=1):
            bx, by, bw, bh = item["bbox"]
            docs.append(
                new_annotation_doc(
                    task_id=task_id,
                    image_id=image_id,
                    n=idx,
                    kind=item["kind"],
                    x1=bx,
                    y1=by,
                    x2=r3(bx + bw),
                    y2=r3(by + bh),
                    transcription=item["transcription"],
                    user_id=user_id,
                    source="auto",
                    shape_type=item["shape"],
                    points=item["points"],
                    attributes={"confidence": item["confidence"]},
                )
            )

        if docs:
            insert_annotations(docs)
        touch(task_id)
        write_annotation_snapshots([image])

    return len(docs)
