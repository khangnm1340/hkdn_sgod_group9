"""ZIP import validation / confirmation and dataset export.

Contract: docs/database-and-api-spec.md §5.6, §5.7 and §6.

Design notes
------------
* ``analyze_archive`` is a pure function over a ``zipfile.ZipFile``. It never
  extracts anything to disk: every entry is read through a bounded stream, so
  path traversal ("zip slip") is impossible by construction and expansion
  bombs are cut off by per-entry and total limits.
* The same function runs at *validate* time (to build the report) and again at
  *confirm* time (so a tampered staged file can never skip validation).
* ``confirm_import`` writes the image files to the local storage folder, then
  inserts the dataset, media and annotations rows into PostgreSQL in ONE
  transaction. On any failure the transaction is rolled back and the files
  already written are deleted, so a failed import never leaves a partial
  dataset behind.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import posixpath
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from PIL import Image as PILImage

from datasets import repo
from datasets.constants import BatchStatus, Kind, Review
from datasets.job_services import refresh_job_status
from store import objects
from store.db import new_id, now

from .models import ImportBatch
from store.objects import delete_quietly, get_store

FORMAT_NAME = "annotation-platform"
FORMAT_VERSION = 1
ANNOTATIONS_FILE = "annotations.json"
IMAGES_PREFIX = "images/"
ALLOWED_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png"}
ALLOWED_EXTENSIONS = (".jpg", ".jpeg", ".png")
MAX_REPORTED_ERRORS = 200

# Dataset formats (CVAT names: GET /server/annotation/formats).
FMT_LABEL_SPACE = "Label Space 1.0"
FMT_COCO = "COCO 1.0"
IMPORT_FORMATS = (FMT_LABEL_SPACE, FMT_COCO, "CVAT 1.1", "YOLO 1.1", "Pascal VOC 1.1",
                  "ICDAR Localization 1.0", "WiderFace 1.0")
EXPORT_FORMATS = IMPORT_FORMATS
COCO_JSON = re.compile(r"^annotations/[^/]+\.json$", re.IGNORECASE)
COCO_EXPORT_FILE = "annotations/instances_default.json"


class ExportTooLarge(Exception):
    """Raised when the dataset would exceed ``EXPORT_MAX_BYTES`` (0 = no limit, like CVAT)."""


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------


@dataclass
class ImagePlan:
    path: str  # logical path, e.g. "images/a.jpg" (a single wrapping folder is stripped)
    filename: str  # basename
    width: int
    height: int
    mime_type: str
    size_bytes: int
    sha256: str
    entry: str = ""  # real entry name inside the ZIP, e.g. "dataset/images/a.jpg"


@dataclass
class AnnotationPlan:
    image_path: str
    kind: str
    x1: Decimal
    y1: Decimal
    x2: Decimal
    y2: Decimal
    transcription: str | None
    label: str = ""  # project label name; defaults to the kind


@dataclass
class Analysis:
    images: list[ImagePlan] = field(default_factory=list)
    annotations: list[AnnotationPlan] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    errors_count: int = 0
    format: str = ""

    def error(self, location: str, code: str, message: str) -> None:
        self.errors_count += 1
        if len(self.errors) < MAX_REPORTED_ERRORS:
            self.errors.append(
                {"location": location, "code": code, "message": message}
            )

    def warn(self, location: str, code: str, message: str) -> None:
        self.warnings.append(
            {"location": location, "code": code, "message": message}
        )

    @property
    def ok(self) -> bool:
        return self.errors_count == 0

    def report(self) -> dict:
        ocr = sum(1 for a in self.annotations if a.kind == Kind.OCR)
        face = sum(1 for a in self.annotations if a.kind == Kind.FACE)
        return {
            "status": "validated" if self.ok else "failed",
            "format": self.format,
            "summary": {
                "images_found": len(self.images),
                "annotations_found": len(self.annotations),
                "ocr_regions": ocr,
                "face_regions": face,
                "errors_count": self.errors_count,
                "warnings_count": len(self.warnings),
            },
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _unsafe_name(name: str) -> bool:
    """True for absolute paths, drive letters, backslashes, '..' or NUL."""
    if not name or "\x00" in name or "\\" in name or name.startswith("/"):
        return True
    if len(name) > 1 and name[1] == ":":
        return True
    parts = name.split("/")
    return any(p == ".." for p in parts)


def _read_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes | None:
    """Read an entry, returning None if it is larger than ``limit`` bytes."""
    with zf.open(info) as fh:
        data = fh.read(limit + 1)
    return None if len(data) > limit else data


def _decode_image(data: bytes) -> tuple[str, int, int]:
    """Return (mime, width, height) or raise ValueError for a bad image."""
    try:
        with PILImage.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            probe.verify()
        with PILImage.open(io.BytesIO(data)) as img:
            width, height = img.size
            img.load()
    except Exception as exc:  # Pillow raises many types, incl. bomb errors
        raise ValueError("Không giải mã được ảnh (tệp hỏng hoặc không phải ảnh).") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ValueError(f"Định dạng ảnh '{fmt}' không được hỗ trợ (chỉ JPEG/PNG).")
    if width < 1 or height < 1:
        raise ValueError("Kích thước ảnh không hợp lệ.")
    if max(width, height) > settings.IMPORT_MAX_IMAGE_SIDE:
        raise ValueError(
            f"Ảnh quá lớn ({width}x{height}); tối đa {settings.IMPORT_MAX_IMAGE_SIDE}px mỗi cạnh."
        )
    return ALLOWED_FORMATS[fmt], width, height


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def _fmt(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:g}"


# Files that operating systems add to archives; skipped silently.
_JUNK = re.compile(r"(^|/)(__MACOSX/|\.DS_Store$|Thumbs\.db$|desktop\.ini$)", re.IGNORECASE)


def _wrapper_prefix(names: list[str]) -> str:
    """"dataset/" when every file sits inside that one top-level folder, else ""."""
    if not names or any("/" not in n for n in names):
        return ""
    tops = {n.split("/", 1)[0] for n in names}
    return f"{tops.pop()}/" if len(tops) == 1 else ""


def analyze_archive(zf: zipfile.ZipFile, fmt: str = FMT_LABEL_SPACE) -> Analysis:
    """Validate a ZIP and return an :class:`Analysis` (never writes to disk).

    Accepted layout: JPG/PNG images in any folder plus an optional
    ``annotations.json`` at the top. If the whole archive is wrapped in one
    folder (zipping "dataset/" instead of its contents), that folder is
    stripped. OS junk files (__MACOSX/, .DS_Store, Thumbs.db) are ignored.

    Other formats (see imports/formats.py): COCO 1.0, CVAT 1.1, YOLO 1.1,
    Pascal VOC 1.1, or ``auto`` to detect the format from the file names.
    """
    result = Analysis()
    infos = zf.infolist()

    if len(infos) > settings.IMPORT_MAX_FILES:
        result.error(
            "archive", "too_many_files",
            f"Gói ZIP có {len(infos)} mục, vượt giới hạn {settings.IMPORT_MAX_FILES}.",
        )
        return result

    # ---- pass 1: structural checks on entry names ------------------------
    from . import formats as F  # format registry (CVAT 1.1, YOLO 1.1, Pascal VOC 1.1, auto-detect)

    seen: set[str] = set()
    image_infos: dict[str, zipfile.ZipInfo] = {}  # logical name -> entry
    ann_infos: list[tuple[str, zipfile.ZipInfo]] = []  # (logical name, entry) of annotation files

    files = []
    for info in infos:
        if _unsafe_name(info.filename):
            result.error(info.filename, "unsafe_path", f'Đường dẫn không an toàn trong ZIP: "{info.filename}".')
        elif not info.is_dir() and not _JUNK.search(info.filename):
            files.append(info)
    prefix = _wrapper_prefix([i.filename for i in files])
    if fmt == F.FMT_AUTO:
        fmt = F.detect([i.filename[len(prefix):] for i in files])
    result.format = fmt

    for info in files:
        name = info.filename[len(prefix):]
        key = name.lower()
        if key in seen:
            result.error(name, "duplicate_path", f'Đường dẫn bị trùng trong ZIP: "{name}".')
            continue
        seen.add(key)
        if info.flag_bits & 0x1:
            result.error(name, "encrypted", f'Tệp "{name}" được mã hóa, không hỗ trợ.')
            continue
        role = F.role(fmt, name)
        if role == "ann":
            ann_infos.append((name, info))
        elif role == "aux":
            continue
        elif name.lower().endswith(ALLOWED_EXTENSIONS):
            image_infos[name] = info
        else:
            other = F.detect([name])
            hint = ""
            if F.role(other, name) == "ann" and other != fmt:
                hint = f' Tệp này giống format "{other}": hãy chọn Import format = {other} (hoặc Auto).'
            result.error(name, "wrong_format" if hint else "unsupported_file",
                         f'Tệp không được hỗ trợ trong gói ZIP: "{name}" (format {fmt}: ảnh JPG/PNG và '
                         f'{F.EXPECTED[fmt]}).' + hint)

    # ---- pass 2: decode images with bounded reads ------------------------
    total = 0
    for name, info in sorted(image_infos.items()):
        if info.compress_size and info.file_size / info.compress_size > settings.IMPORT_MAX_RATIO:
            result.error(name, "suspicious_ratio", f'Tỉ lệ nén bất thường ở "{name}" (nghi ngờ zip bomb).')
            continue
        data = _read_bounded(zf, info, settings.IMPORT_MAX_IMAGE_BYTES)
        if data is None:
            result.error(name, "image_too_large", f'Ảnh "{name}" vượt giới hạn dung lượng.')
            continue
        total += len(data)
        if total > settings.IMPORT_MAX_TOTAL_BYTES:
            result.error("archive", "too_large", "Tổng dung lượng giải nén vượt giới hạn cho phép.")
            break
        try:
            mime, width, height = _decode_image(data)
        except ValueError as exc:
            result.error(name, "invalid_image", f'"{name}": {exc}')
            continue
        result.images.append(
            ImagePlan(
                path=name,
                filename=posixpath.basename(name),
                width=width,
                height=height,
                mime_type=mime,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                entry=info.filename,
            )
        )

    if not image_infos:
        result.error("archive", "no_images", "Gói ZIP không chứa ảnh JPG/PNG nào.")

    # ---- pass 3: annotation files of the chosen format --------------------
    if fmt == FMT_LABEL_SPACE:
        for _name, info in ann_infos:
            _analyze_annotations(zf, info, result)
    elif fmt == FMT_COCO:
        if not ann_infos:
            result.error("archive", "missing_annotations",
                         "Format COCO 1.0 cần tệp annotations/instances_default.json trong ZIP.")
        for _name, info in ann_infos:
            _analyze_coco(zf, info, result)
    else:
        F.parse(fmt, zf, ann_infos, result)
    return result


def _load_annotation_doc(raw: bytes | None, result: Analysis) -> dict | None:
    """Parse annotations.json bytes; record an error and return None if unusable."""
    loc = ANNOTATIONS_FILE
    if raw is None:
        result.error(loc, "json_too_large", "annotations.json vượt giới hạn dung lượng.")
        return None
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        result.error(loc, "invalid_json", "annotations.json không phải JSON UTF-8 hợp lệ.")
        return None
    if not isinstance(doc, dict):
        result.error(loc, "invalid_format", "annotations.json phải là một đối tượng JSON.")
        return None
    if doc.get("format") != FORMAT_NAME or doc.get("version") != FORMAT_VERSION:
        result.error(
            loc, "invalid_format",
            f'Định dạng không đúng: cần format="{FORMAT_NAME}", version={FORMAT_VERSION}.',
        )
        return None
    return doc


def _validate_annotation_doc(doc: dict, result: Analysis, resolve, not_found: str, known=lambda n: False,
                             loc: str = ANNOTATIONS_FILE) -> None:
    """Validate images/annotations of a parsed document.

    ``resolve(name)`` returns an object with ``path``, ``width`` and ``height``
    (or None if the image cannot be used); ``not_found`` is a message template
    with one ``{}`` for the missing name; ``known(name)`` suppresses the
    "missing" error for entries whose problem was already reported elsewhere.
    ``loc`` names the file in error locations.
    """
    declared = doc.get("images", [])
    anns = doc.get("annotations", [])
    if not isinstance(declared, list) or not isinstance(anns, list):
        result.error(loc, "invalid_format", '"images" và "annotations" phải là mảng.')
        return

    for i, entry in enumerate(declared, start=1):
        where = f"{loc} images #{i}"
        if not isinstance(entry, dict) or not isinstance(entry.get("file_name"), str):
            result.error(where, "invalid_image_entry", 'Mục ảnh thiếu "file_name".')
            continue
        fname = entry["file_name"]
        plan = resolve(fname)
        if plan is None:
            if not known(fname):
                result.error(where, "missing_image", not_found.format(fname))
            continue
        if entry.get("width") != plan.width or entry.get("height") != plan.height:
            result.error(
                where, "dimension_mismatch",
                f'Kích thước khai báo của "{fname}" ({entry.get("width")}x{entry.get("height")}) '
                f"khác ảnh thật ({plan.width}x{plan.height}).",
            )

    seen_ids: set[str] = set()
    for i, ann in enumerate(anns, start=1):
        where = f"{loc} #{i}"
        if not isinstance(ann, dict):
            result.error(where, "invalid_annotation", "Annotation phải là một đối tượng JSON.")
            continue
        ann_id = ann.get("id")
        if ann_id is not None:
            if not isinstance(ann_id, str) or ann_id in seen_ids:
                result.error(where, "duplicate_id", f'"id" annotation trùng hoặc không hợp lệ: {ann_id!r}.')
                continue
            seen_ids.add(ann_id)

        fname = ann.get("image_file_name")
        plan = resolve(fname) if isinstance(fname, str) else None
        if plan is None:
            result.error(where, "missing_image", not_found.format(fname))
            continue

        kind = ann.get("kind")
        if kind not in (Kind.OCR, Kind.FACE):
            result.error(where, "invalid_kind", 'Trường "kind" phải là "ocr" hoặc "face".')
            continue

        bbox = ann.get("bbox")
        nums = [_number(v) for v in bbox] if isinstance(bbox, list) and len(bbox) == 4 else None
        if nums is None or any(n is None for n in nums):
            result.error(where, "invalid_bbox", '"bbox" phải là [x, y, width, height] gồm 4 số hữu hạn.')
            continue
        x, y, w, h = nums
        x2, y2 = x + w, y + h
        if x < 0 or y < 0 or w <= 0 or h <= 0:
            result.error(where, "invalid_bbox", "Tọa độ bounding box phải có x, y >= 0 và width, height > 0.")
            continue
        if x2 > plan.width:
            result.error(where, "bbox_out_of_bounds",
                         f"Tọa độ bounding box vượt quá kích thước ảnh (x2={_fmt(x2)} > width={plan.width}).")
            continue
        if y2 > plan.height:
            result.error(where, "bbox_out_of_bounds",
                         f"Tọa độ bounding box vượt quá kích thước ảnh (y2={_fmt(y2)} > height={plan.height}).")
            continue

        label = ann.get("label", kind)
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 60:
            result.error(where, "invalid_label", 'Trường "label" phải là chuỗi 1-60 ký tự.')
            continue

        transcription = ann.get("transcription")
        if kind == Kind.OCR and not isinstance(transcription, str):
            result.error(where, "missing_transcription", 'Annotation OCR bắt buộc có "transcription" (chuỗi).')
            continue
        if kind == Kind.FACE and "transcription" in ann:
            result.error(where, "unexpected_transcription", 'Annotation face không được có "transcription".')
            continue

        result.annotations.append(
            AnnotationPlan(
                image_path=plan.path,
                kind=kind,
                x1=Decimal(repr(x)).quantize(Decimal("0.001")),
                y1=Decimal(repr(y)).quantize(Decimal("0.001")),
                x2=Decimal(repr(x2)).quantize(Decimal("0.001")),
                y2=Decimal(repr(y2)).quantize(Decimal("0.001")),
                transcription=transcription if kind == Kind.OCR else None,
                label=label.strip(),
            )
        )


def _zip_resolver(zf, result: Analysis):
    """(resolve, known) for annotation files inside an import ZIP."""
    by_path = {img.path: img for img in result.images}
    by_base: dict[str, list] = {}
    for img in result.images:
        by_base.setdefault(img.filename, []).append(img)
    prefix = _wrapper_prefix([n for n in zf.namelist() if not n.endswith("/") and not _JUNK.search(n)])
    names = {n[len(prefix):] for n in zf.namelist()}

    def resolve(name):
        """Exact path first, then the bare file name if exactly one image has it."""
        if not isinstance(name, str):
            return None
        hit = by_path.get(name) or by_path.get(name[len(prefix):] if name.startswith(prefix) and prefix else name)
        hit = hit or by_path.get(IMAGES_PREFIX + name)  # COCO file_name is relative to images/
        if hit is None:
            cands = by_base.get(posixpath.basename(name.replace("\\", "/")), [])
            hit = cands[0] if len(cands) == 1 else None
        return hit

    return resolve, (lambda n: n in names or IMAGES_PREFIX + str(n) in names)


def _analyze_annotations(zf, info, result: Analysis) -> None:
    """annotations.json inside an import ZIP, checked against the ZIP's images."""
    doc = _load_annotation_doc(_read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES), result)
    if doc is None:
        return
    resolve, known = _zip_resolver(zf, result)
    _validate_annotation_doc(doc, result, resolve, 'Không tìm thấy tệp ảnh "{}" trong gói ZIP.', known=known)


def kind_for_label(name: str) -> str:
    """Label "face" (any case) -> face box; every other label -> OCR text region."""
    return Kind.FACE if name.strip().lower() == Kind.FACE else Kind.OCR


def coco_to_doc(coco, loc: str, result: Analysis) -> dict | None:
    """Translate a COCO 1.0 instances file into our internal annotation document.

    Categories become labels; the kind follows :func:`kind_for_label`; an OCR
    text is read from ``attributes.transcription`` (or ``attributes.text``),
    as CVAT stores attributes. Returns None after recording an error.
    """
    if not isinstance(coco, dict) or not all(isinstance(coco.get(k), list) for k in ("images", "annotations", "categories")):
        result.error(loc, "invalid_format", 'Tệp COCO phải có các mảng "images", "annotations", "categories".')
        return None
    cats = {}
    for c in coco["categories"]:
        if isinstance(c, dict) and isinstance(c.get("name"), str) and c.get("id") is not None:
            cats[c["id"]] = c["name"]
    images, by_id = [], {}
    for img in coco["images"]:
        if not isinstance(img, dict):
            images.append(img)
            continue
        images.append({"file_name": img.get("file_name"), "width": img.get("width"), "height": img.get("height")})
        by_id[img.get("id")] = img.get("file_name")
    anns = []
    for i, a in enumerate(coco["annotations"], start=1):
        if not isinstance(a, dict):
            anns.append(a)
            continue
        if a.get("image_id") not in by_id:
            result.error(f"{loc} #{i}", "missing_image", f"image_id {a.get('image_id')!r} không có trong \"images\".")
            continue
        if a.get("category_id") not in cats:
            result.error(f"{loc} #{i}", "invalid_category", f"category_id {a.get('category_id')!r} không có trong \"categories\".")
            continue
        label = cats[a["category_id"]]
        entry = {"image_file_name": by_id[a["image_id"]], "kind": kind_for_label(label), "label": label,
                 "bbox": a.get("bbox")}
        if entry["kind"] == Kind.OCR:
            attrs = a.get("attributes") if isinstance(a.get("attributes"), dict) else {}
            text = attrs.get("transcription", attrs.get("text", ""))
            entry["transcription"] = text if isinstance(text, str) else str(text)
        anns.append(entry)
    return {"images": images, "annotations": anns}


def _analyze_coco(zf, info, result: Analysis) -> None:
    loc = info.filename.rsplit("/", 1)[-1]
    raw = _read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES)
    if raw is None:
        result.error(loc, "json_too_large", f"{loc} vượt giới hạn dung lượng.")
        return
    try:
        coco = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        result.error(loc, "invalid_json", f"{loc} không phải JSON UTF-8 hợp lệ.")
        return
    doc = coco_to_doc(coco, loc, result)
    if doc is not None:
        resolve, known = _zip_resolver(zf, result)
        _validate_annotation_doc(doc, result, resolve, 'Không tìm thấy tệp ảnh "{}" trong gói ZIP.', known=known, loc=loc)


def labels_in_file(analysis: Analysis) -> list[str]:
    """Label names used by the annotations, in first-seen order (case-insensitive unique)."""
    seen, out = set(), []
    for a in analysis.annotations:
        name = a.label or a.kind
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out


def remap_generic_labels(analysis: Analysis, labels: list[dict]) -> None:
    """ICDAR files have no label names, so their boxes arrive as "text".

    In a project that has no "text" label they take the project's first OCR label
    (any label other than "face"), so an ICDAR dataset imports into an OCR project
    as it is. A project without labels keeps "text" (it becomes the project's label).
    """
    from .formats import ICDAR_LABEL

    names = {lbl["name"].lower() for lbl in labels}
    if not labels or ICDAR_LABEL in names:
        return
    ocr = [lbl["name"] for lbl in labels if kind_for_label(lbl["name"]) == Kind.OCR]
    if not ocr:
        return
    for a in analysis.annotations:
        if a.kind == Kind.OCR and (a.label or "").lower() == ICDAR_LABEL:
            a.label = ocr[0]


def check_labels(analysis: Analysis, labels: list[dict]) -> list[str]:
    """CVAT load_dataset_data(): every label used in the file must exist in the project.

    A project without labels is the exception: it takes the file's labels
    (returned so the caller can store them). Otherwise an unknown label is an
    error, as CVAT's 'Target project does not have label with name "X"'.
    """
    used = labels_in_file(analysis)
    if not labels:
        return used
    known = {lbl["name"].lower() for lbl in labels}
    for name in used:
        if name.lower() not in known:
            analysis.error("labels", "unknown_label",
                           f'Target project does not have label with name "{name}" — project chỉ có: '
                           f'{", ".join(lbl["name"] for lbl in labels)}. Thêm label này vào project hoặc sửa tệp.')
    return []


# --------------------------------------------------------------------------
# Confirm: files in the storage folder, rows in PostgreSQL
# --------------------------------------------------------------------------


def _ext(mime: str) -> str:
    return ".png" if mime == "image/png" else ".jpg"


def media_key(dataset_id: str, media_id: str, mime: str) -> str:
    """raw-images/<project_id>/<media_id>.jpg (inside STORAGE_DIR)."""
    return objects.key("images", f"{dataset_id}/{media_id}{_ext(mime)}")


def annotation_snapshot_key(dataset_id: str, media_id: str) -> str:
    """annotations/<project_id>/<media_id>.json (inside STORAGE_DIR)."""
    return objects.key("annotations", f"{dataset_id}/{media_id}.json")


def write_annotation_snapshots(media: list[dict]) -> None:
    """Copy the current boxes of each image to storage/annotations/ as JSON.

    PostgreSQL stays the source of truth (the app reads from it); these files are a
    readable copy per image for checking and archiving. Best effort: a failure
    here never undoes the import or the save.
    """
    if not media:
        return
    store = get_store()
    by_media: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in media]):
        by_media.setdefault(a["media_id"], []).append(a)
    for m in media:
        doc = {
            "format": FORMAT_NAME, "version": FORMAT_VERSION, "project_id": m["dataset_id"],
            "image": {"id": m["_id"], "file_name": m["original_filename"], "width": m["width"], "height": m["height"],
                      "storage": m["storage"]},
            "annotations": [annotation_json(a) for a in by_media.get(m["_id"], [])],
        }
        try:
            store.put(annotation_snapshot_key(m["dataset_id"], m["_id"]), _dump(doc).encode("utf-8"), "application/json")
        except Exception:
            import logging
            logging.getLogger(__name__).warning("could not write annotation snapshot for %s", m["_id"], exc_info=True)


def _upload_media(zf, analysis: Analysis, dataset_id: str, user_id: int, batch_id: str, first_order: int,
                  t, uploaded: list[str], progress=None) -> tuple[list[dict], list[dict]]:
    """Write every planned image to the storage folder; return (media docs, annotation docs) to insert.

    Keys of uploaded objects are appended to ``uploaded`` as they are written,
    so the caller can delete them if anything fails later.
    """
    store = get_store()
    labeled = {a.image_path for a in analysis.annotations}
    media, by_path = [], {}
    total = len(analysis.images) or 1
    for i, plan in enumerate(analysis.images):
        data = _read_bounded(zf, zf.getinfo(plan.entry or plan.path), settings.IMPORT_MAX_IMAGE_BYTES)
        if data is None or hashlib.sha256(data).hexdigest() != plan.sha256:
            raise ValueError(f"Ảnh {plan.path} đã thay đổi sau khi kiểm tra.")
        media_id = new_id()
        key = media_key(dataset_id, media_id, plan.mime_type)
        store.put(key, data, plan.mime_type)
        uploaded.append(key)
        media.append({
            "_id": media_id, "dataset_id": dataset_id, "type": "image", "order": first_order + i,
            "original_filename": plan.filename[:255], "width": plan.width, "height": plan.height,
            "mime_type": plan.mime_type, "size_bytes": plan.size_bytes, "sha256": plan.sha256,
            "storage": objects.storage_ref(key), "job_id": None,
            "review_status": Review.PENDING if plan.path in labeled else Review.UNLABELED,
            "uploaded_by": user_id, "import_batch_id": batch_id, "created_at": t,
        })
        by_path[plan.path] = media_id
        if progress is not None:
            progress((i + 1) / total)
    anns = [
        repo.new_annotation_doc(dataset_id, by_path[a.image_path], n, a.kind, a.x1, a.y1, a.x2, a.y2,
                                a.transcription, user_id, "import", batch_id, t, label=a.label)
        for n, a in enumerate(analysis.annotations, start=1)
    ]
    return media, anns


def _create_dataset(zf, analysis: Analysis, name: str, user_id: int, description: str, batch_id: str,
                    labels: list[dict] | None = None) -> dict:
    """Write the image files, then insert dataset + media + annotations and mark the batch imported.

    The rows are inserted in one transaction; on any failure it is rolled back
    and the files already written are deleted.
    """
    dataset_id = new_id()
    t = now()
    uploaded: list[str] = []
    try:
        media, anns = _upload_media(zf, analysis, dataset_id, user_id, batch_id, 1, t, uploaded)
        with transaction.atomic():
            dataset = repo.create_dataset(name, description, user_id, labels=labels,
                                          media_count=len(analysis.images), dataset_id=dataset_id)
            repo.insert_media(media)
            repo.insert_annotations(anns)
            ImportBatch.objects.filter(pk=batch_id).update(
                status=BatchStatus.IMPORTED, dataset_id=dataset_id, confirmed_at=now())
    except Exception:
        delete_quietly(uploaded)
        raise
    write_annotation_snapshots(media)
    return dataset


def import_into_dataset(zf, analysis: Analysis, dataset: dict, user_id: int, rq_id: str, progress=None) -> dict:
    """CVAT "Import dataset" into an existing project: append images + annotations.

    ``analysis`` must be ok (and checked against the project's labels). On any
    failure nothing is inserted (one transaction) and the written files are deleted.
    Returns {"images": n, "annotations": m}.
    """
    dataset_id = dataset["_id"]
    t = now()
    uploaded: list[str] = []
    # Reserve a block of order numbers so concurrent imports never collide.
    first = repo.reserve_media_orders(dataset_id, len(analysis.images))
    try:
        media, anns = _upload_media(zf, analysis, dataset_id, user_id, rq_id, first, t, uploaded, progress)
        with transaction.atomic():
            repo.insert_media(media)
            repo.insert_annotations(anns)
    except Exception:
        delete_quietly(uploaded)
        raise
    write_annotation_snapshots(media)
    return {"images": len(media), "annotations": len(anns)}


def confirm_import(batch: dict, user_id: int, description: str = "", labels: list[dict] | None = None) -> dict:
    """Re-validate the staged ZIP and create the dataset. Raises ValueError if invalid."""
    with tempfile.SpooledTemporaryFile(max_size=64 * 1024 * 1024) as fh:
        get_store().download(batch["staged_key"], fh)
        fh.seek(0)
        with zipfile.ZipFile(fh) as zf:
            analysis = analyze_archive(zf)
            if not analysis.ok:
                raise ValueError("Gói ZIP không còn hợp lệ.")
            dataset = _create_dataset(zf, analysis, batch["dataset_name"], user_id, description, batch["_id"], labels)
    delete_quietly([batch["staged_key"]])
    ImportBatch.objects.filter(pk=batch["_id"]).update(staged_key=None)
    return dataset


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def _num(v) -> int | float:
    f = round(float(v), 3)
    return int(f) if f.is_integer() else f


def _image_path(media: dict) -> str:
    base = posixpath.basename(media["original_filename"].replace("\\", "/")) or "image"
    return f"{IMAGES_PREFIX}{media['_id']}_{base}"


def annotation_json(a: dict, path: str | None = None) -> dict:
    entry = {"id": a["_id"]}
    if path is not None:
        entry["image_file_name"] = path
    entry["kind"] = a["kind"]
    entry["label"] = a.get("label") or a["kind"]
    entry["bbox"] = [_num(a["x1"]), _num(a["y1"]), _num(a["x2"] - a["x1"]), _num(a["y2"] - a["y1"])]
    if a["kind"] == Kind.OCR:
        entry["transcription"] = a.get("transcription") or ""
    return entry


def _scoped_media(dataset: dict, job: dict | None = None) -> list[dict]:
    if job is None:
        return repo.media_list(dataset["_id"])
    return repo.media_list(dataset["_id"], job_id=job["_id"])


def _build_doc(media: list[dict], labels: list[dict] | None = None) -> dict:
    by_media: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in media]):
        by_media.setdefault(a["media_id"], []).append(a)
    images, anns = [], []
    for m in media:
        path = _image_path(m)
        images.append({"file_name": path, "width": m["width"], "height": m["height"]})
        anns.extend(annotation_json(a, path) for a in by_media.get(m["_id"], []))
    doc = {"format": FORMAT_NAME, "version": FORMAT_VERSION}
    if labels is not None:
        doc["labels"] = labels
    doc.update(images=images, annotations=anns)
    return doc


def _dump(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2)


def export_annotations_json(dataset: dict, job: dict | None = None) -> bytes:
    """annotations.json only (no images): CVAT-style "Export annotations"."""
    return _dump(_build_doc(_scoped_media(dataset, job))).encode("utf-8")


def export_dataset(dataset: dict, job: dict | None = None):
    """Build the export ZIP (images read from the storage folder); return an open temp file at position 0.

    Raises :class:`ExportTooLarge` if the images exceed ``EXPORT_MAX_BYTES``.
    """
    media = _scoped_media(dataset, job)
    if settings.EXPORT_MAX_BYTES and sum(m["size_bytes"] for m in media) > settings.EXPORT_MAX_BYTES:
        raise ExportTooLarge()
    store = get_store()
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for m in media:
            zf.writestr(_image_path(m), store.get(objects.key_of(m["storage"])))
        zf.writestr(ANNOTATIONS_FILE, _dump(_build_doc(media)))
    tmp.seek(0)
    return tmp


def build_coco(media: list[dict], labels: list[dict]) -> dict:
    """COCO 1.0 "instances" document, the way CVAT writes it (bbox = [x, y, w, h])."""
    cat_ids = {}
    categories = []

    def cat(name: str) -> int:
        key = name.lower()
        if key not in cat_ids:
            cat_ids[key] = len(categories) + 1
            categories.append({"id": cat_ids[key], "name": name, "supercategory": ""})
        return cat_ids[key]

    for lbl in labels:
        cat(lbl["name"])
    by_media: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in media]):
        by_media.setdefault(a["media_id"], []).append(a)
    images, anns = [], []
    for i, m in enumerate(media, start=1):
        images.append({"id": i, "width": m["width"], "height": m["height"],
                       "file_name": _image_path(m)[len(IMAGES_PREFIX):], "license": 0,
                       "flickr_url": "", "coco_url": "", "date_captured": 0})
        for a in by_media.get(m["_id"], []):
            w, h = _num(a["x2"] - a["x1"]), _num(a["y2"] - a["y1"])
            attrs = {"occluded": False}
            if a["kind"] == Kind.OCR:
                attrs["transcription"] = a.get("transcription") or ""
            anns.append({"id": len(anns) + 1, "image_id": i, "category_id": cat(a.get("label") or a["kind"]),
                         "segmentation": [], "area": _num(w * h), "bbox": [_num(a["x1"]), _num(a["y1"]), w, h],
                         "iscrowd": 0, "attributes": attrs})
    return {"licenses": [{"name": "", "id": 0, "url": ""}],
            "info": {"contributor": "", "date_created": "", "description": "", "url": "", "version": "", "year": ""},
            "categories": categories, "images": images, "annotations": anns}


def export_archive(dataset: dict, fmt: str, save_images: bool, progress=None, job: dict | None = None):
    """CVAT "Export dataset": a ZIP in ``fmt``, with or without the images.

    Label Space 1.0 -> images/… + annotations.json
    COCO 1.0        -> images/… + annotations/instances_default.json
    CVAT 1.1, YOLO 1.1, Pascal VOC 1.1, ICDAR Localization 1.0, WiderFace 1.0 -> imports/formats.py
    ``job`` limits the export to that job's images (CVAT "Export job dataset").
    Returns an open temp file at position 0. Raises :class:`ExportTooLarge`.
    """
    media = _scoped_media(dataset, job)
    labels = repo.project_labels(dataset)
    if save_images and settings.EXPORT_MAX_BYTES and sum(m["size_bytes"] for m in media) > settings.EXPORT_MAX_BYTES:
        raise ExportTooLarge()
    store = get_store()
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        if fmt not in (FMT_LABEL_SPACE, FMT_COCO):
            from . import formats
            formats.write(fmt, zf, dataset, media, labels, save_images, store, progress)
        elif save_images:
            for i, m in enumerate(media, start=1):
                zf.writestr(_image_path(m), store.get(objects.key_of(m["storage"])))
                if progress is not None:
                    progress(i / (len(media) or 1))
        if fmt == FMT_COCO:
            zf.writestr(COCO_EXPORT_FILE, _dump(build_coco(media, labels)))
        elif fmt == FMT_LABEL_SPACE:
            zf.writestr(ANNOTATIONS_FILE, _dump(_build_doc(media, labels)))
    tmp.seek(0)
    return tmp


# --------------------------------------------------------------------------
# Import annotations into an existing dataset or job ("Import annotations")
# --------------------------------------------------------------------------

_UUID_PREFIX = re.compile(
    r"^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})_"
)


@dataclass
class _Resolved:
    path: str  # media id
    width: int
    height: int


def _resolver(media: list[dict]):
    """Match annotation file names to media.

    1. ``<media-uuid>_<name>`` (our own export naming) -> that image.
    2. otherwise the original file name, only if exactly one image has it.
    """
    by_id = {m["_id"]: m for m in media}
    by_name: dict[str, list[dict]] = {}
    for m in media:
        by_name.setdefault(m["original_filename"], []).append(m)

    def resolve(name):
        if not isinstance(name, str):
            return None
        base = posixpath.basename(name.replace("\\", "/"))
        match = _UUID_PREFIX.match(base)
        m = by_id.get(match.group(1).lower()) if match else None
        if m is None:
            cands = by_name.get(base, [])
            if len(cands) != 1:
                return None
            m = cands[0]
        return _Resolved(m["_id"], m["width"], m["height"])

    return resolve


MODE_MERGE = "merge"
MODE_REPLACE = "replace"


def import_annotations(dataset: dict, user_id: int, raw: bytes | None, mode: str, job: dict | None = None):
    """Validate then apply annotations.json to a dataset (or only to ``job``'s images).

    ``merge`` keeps existing annotations and skips exact duplicates;
    ``replace`` deletes the current annotations of the scope first. Nothing is
    written unless the whole file is valid. Returns (analysis, added, skipped, deleted).
    """
    media = _scoped_media(dataset, job)
    result = Analysis()
    doc = _load_annotation_doc(raw, result)
    if doc is not None:
        _validate_annotation_doc(
            doc, result, _resolver(media),
            'Không tìm thấy ảnh "{}" trong ' + ("job này" if job is not None else "dataset")
            + " (hoặc có nhiều ảnh trùng tên).",
        )
    if not result.ok:
        return result, 0, 0, 0

    ids = [m["_id"] for m in media]
    existing: set = set()
    if mode == MODE_MERGE:
        existing = {repo.annotation_key(a["media_id"], a) for a in repo.annotations_for(ids)}
    t = now()
    fresh, skipped = [], 0
    for n, a in enumerate(result.annotations, start=1):
        docu = repo.new_annotation_doc(dataset["_id"], a.image_path, n, a.kind, a.x1, a.y1, a.x2, a.y2,
                                       a.transcription, user_id, "import", None, t, label=a.label)
        key = repo.annotation_key(a.image_path, docu)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        fresh.append(docu)

    deleted = 0
    with transaction.atomic():
        if mode == MODE_REPLACE and ids:
            deleted = repo.delete_annotations(ids)
        if fresh:
            repo.insert_annotations(fresh)
        repo.sync_review_status(ids)
        repo.touch(dataset["_id"])
    if job is not None:
        refresh_job_status(job["_id"])
    write_annotation_snapshots(media)
    return result, len(fresh), skipped, deleted


# --------------------------------------------------------------------------
# Image editor: validate the boxes a user drew on ONE image
# --------------------------------------------------------------------------


def validate_image_annotations(media: dict, items) -> Analysis:
    """Validate the editor payload ``[{kind, bbox:[x,y,w,h], transcription?}]`` for one image.

    Same rules as annotations.json: box inside the image, OCR needs a
    transcription, face must not have one. ``result.annotations`` holds the
    validated boxes; errors are located as ``annotations.json #<n>``.
    """
    result = Analysis()
    if not isinstance(items, list):
        result.error("annotations", "invalid_format", '"annotations" phải là một mảng.')
        return result
    entries = []
    for a in items:
        if not isinstance(a, dict):
            entries.append(a)
            continue
        entry = {"image_file_name": "image", "kind": a.get("kind"), "bbox": a.get("bbox")}
        if a.get("transcription") is not None:
            entry["transcription"] = a["transcription"]
        entries.append(entry)
    doc = {"format": FORMAT_NAME, "version": FORMAT_VERSION, "annotations": entries}
    target = _Resolved(media["_id"], media["width"], media["height"])
    _validate_annotation_doc(doc, result, lambda _name: target, "Không tìm thấy ảnh.")
    return result
