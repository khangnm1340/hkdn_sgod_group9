"""ZIP validation, initial dataset import into empty tasks, and dataset export.

Archives are validated with bounded reads before writing images or annotations.
Image files are stored locally and rows are inserted in a transaction; written
files are removed if insertion fails. Background requests manage import runs.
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

from django.conf import settings
from django.db import transaction
from PIL import Image as PILImage

from annotations.geometry import POLYGON, RECTANGLE, GeometryError, validate_shape
from datasets import repo
from datasets.attributes import (
    AttributeValidationError,
    resolve_annotation_attributes,
    validate_attribute_definitions,
)
from datasets.constants import JobType, Kind
from datasets.job_services import refresh_job_status
from store import objects
from store.db import new_id, now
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
    x1: float
    y1: float
    x2: float
    y2: float
    transcription: str | None
    shape_type: str
    points: list[list[float]]
    attributes: dict = field(default_factory=dict)
    location: str = ""
    legacy_coco_occluded: bool = False


@dataclass
class Analysis:
    images: list[ImagePlan] = field(default_factory=list)
    annotations: list[AnnotationPlan] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    errors_count: int = 0
    format: str = ""
    attribute_definitions: dict = field(default_factory=dict)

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


def analyze_archive(zf: zipfile.ZipFile, fmt: str = FMT_LABEL_SPACE, *,
                    task: dict | None = None) -> Analysis:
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
    from . import (
        formats as F,  # format registry (CVAT 1.1, YOLO 1.1, Pascal VOC 1.1, auto-detect)
    )

    seen: set[str] = set()
    image_infos: dict[str, zipfile.ZipInfo] = {}  # logical name -> entry
    ann_infos: list[tuple[str, zipfile.ZipInfo]] = []  # (logical name, entry) of annotation files

    files = []
    for info in infos:
        if _unsafe_name(info.orig_filename):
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
        entry_type = F.archive_entry_type(fmt, name)
        if entry_type == "ann":
            ann_infos.append((name, info))
        elif entry_type == "aux":
            continue
        elif name.lower().endswith(ALLOWED_EXTENSIONS):
            image_infos[name] = info
        else:
            other = F.detect([name])
            hint = ""
            if F.archive_entry_type(other, name) == "ann" and other != fmt:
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
    if task is not None and result.ok:
        resolve_import_attributes(result, task)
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
    if "attributes" in doc:
        try:
            definitions = validate_attribute_definitions(doc["attributes"])
        except AttributeValidationError as exc:
            result.error(loc, "invalid_attribute_definitions", str(exc))
            return
        # A ZIP may contain multiple annotation files. Merge definitions
        # without silently replacing a conflicting definition.
        for kind, specs in definitions.items():
            current = result.attribute_definitions.setdefault(kind, [])
            by_name = {spec["name"]: spec for spec in current}
            for spec in specs:
                previous = by_name.get(spec["name"])
                if previous is not None and previous != spec:
                    result.error(loc, "attribute_definition_conflict",
                                 f"Conflicting definition for {kind}.{spec['name']}.")
                    return
                if previous is None:
                    current.append(spec)
                    by_name[spec["name"]] = spec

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

        shape_type = ann.get("shape_type", RECTANGLE)
        points = ann.get("points")
        if points is None and shape_type == RECTANGLE:
            bbox = ann.get("bbox")
            nums = [_number(v) for v in bbox] if isinstance(bbox, list) and len(bbox) == 4 else None
            if nums is None or any(value is None for value in nums):
                result.error(where, "invalid_bbox", '"bbox" phải có 4 số hữu hạn.')
                continue
            x, y, width, height = nums
            x2, y2 = x + width, y + height
            if x2 > plan.width or y2 > plan.height:
                detail = (f"x2={_fmt(x2)} > width={plan.width}" if x2 > plan.width
                          else f"y2={_fmt(y2)} > height={plan.height}")
                result.error(where, "bbox_out_of_bounds", f"Tọa độ vượt kích thước ảnh ({detail}).")
                continue
            points = [[x, y], [x2, y2]]
        try:
            points = validate_shape(shape_type, points, plan.width, plan.height)
        except GeometryError as exc:
            code = "bbox_out_of_bounds" if "outside" in str(exc) else "invalid_bbox"
            result.error(where, code, str(exc))
            continue
        xs, ys = zip(*points)
        x, y, x2, y2 = min(xs), min(ys), max(xs), max(ys)

        transcription = ann.get("transcription")
        if kind == Kind.OCR and not isinstance(transcription, str):
            result.error(where, "missing_transcription", 'Annotation OCR bắt buộc có "transcription" (chuỗi).')
            continue
        if kind == Kind.FACE and "transcription" in ann:
            result.error(where, "unexpected_transcription", 'Annotation face không được có "transcription".')
            continue

        attributes = ann.get("attributes", {})
        if not isinstance(attributes, dict):
            result.error(where, "invalid_attributes", "Annotation attributes must be an object.")
            continue

        result.annotations.append(
            AnnotationPlan(
                image_path=plan.path,
                kind=kind,
                x1=x,
                y1=y,
                x2=x2,
                y2=y2,
                transcription=transcription if kind == Kind.OCR else None,
                shape_type=shape_type,
                points=points,
                attributes=dict(attributes),
                location=where,
                legacy_coco_occluded=(result.format == FMT_COCO and
                                      ann.get("_legacy_coco_occluded") is True),
            )
        )


def resolve_import_attributes(result: Analysis, task: dict) -> None:
    """Validate imported definitions/values against the target Task, before any writes.

    The target is never changed. Source definitions must match corresponding
    target definitions; additional target definitions are allowed and defaulted.
    Older files without definitions are checked against the target alone.
    """
    if not result.ok:
        return
    try:
        definitions = validate_attribute_definitions(task.get("attributes", {}))
    except AttributeValidationError as exc:
        result.error("task.attributes", "invalid_attribute_definitions", str(exc))
        return
    target = {kind: {spec["name"]: spec for spec in specs}
              for kind, specs in definitions.items()}
    for kind, specs in result.attribute_definitions.items():
        for spec in specs:
            if target.get(kind, {}).get(spec["name"]) != spec:
                result.error("attributes", "attribute_definition_conflict",
                             f"Target task has no matching definition for {kind}.{spec['name']}.")
    if not result.ok:
        return
    resolved = []
    for i, ann in enumerate(result.annotations, start=1):
        values = dict(ann.attributes)
        # Old versions of this exporter emitted occluded=false for every COCO
        # annotation, even when no such custom attribute existed.
        if (ann.legacy_coco_occluded and "occluded" not in target.get(ann.kind, {})
                and values.get("occluded") is False):
            values.pop("occluded")
        try:
            resolved.append(resolve_annotation_attributes(definitions, ann.kind, values))
        except AttributeValidationError as exc:
            result.error(ann.location or f"annotations #{i}", "invalid_attributes", str(exc))
    if result.ok:
        for ann, values in zip(result.annotations, resolved):
            ann.attributes = values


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

    Categories map to kind using :func:`kind_for_label`; an OCR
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
        entry = {"image_file_name": by_id[a["image_id"]], "kind": kind_for_label(label),
                 "bbox": a.get("bbox")}
        segmentation = a.get("segmentation")
        if isinstance(segmentation, list) and segmentation:
            if len(segmentation) != 1 or not isinstance(segmentation[0], list) or len(segmentation[0]) % 2:
                result.error(f"{loc} #{i}", "invalid_polygon", "MVP hỗ trợ một polygon liền cho mỗi annotation.")
                continue
            coords = segmentation[0]
            entry.update(shape_type=POLYGON, points=[coords[j:j + 2] for j in range(0, len(coords), 2)])
        attrs = a.get("attributes", {})
        if not isinstance(attrs, dict):
            result.error(f"{loc} #{i}", "invalid_attributes", "COCO attributes must be an object.")
            continue
        if entry["kind"] == Kind.OCR:
            text = attrs.get("transcription", attrs.get("text", ""))
            entry["transcription"] = text if isinstance(text, str) else str(text)
        if "label_space_attributes" in a:
            # Exact custom values from our exporter, including names that
            # collide with COCO's transcription/text/occluded conventions.
            entry["attributes"] = a["label_space_attributes"]
        else:
            entry["attributes"] = {k: v for k, v in attrs.items()
                                   if k not in ("transcription", "text")}
            entry["_legacy_coco_occluded"] = True
        anns.append(entry)
    doc = {"images": images, "annotations": anns}
    if "attribute_definitions" in coco:
        doc["attributes"] = coco["attribute_definitions"]
    return doc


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


# --------------------------------------------------------------------------
# Import: files in the storage folder, rows in PostgreSQL
# --------------------------------------------------------------------------


def _ext(mime: str) -> str:
    return ".png" if mime == "image/png" else ".jpg"


def image_key(task_id: str, image_id: str, mime: str) -> str:
    """raw-images/<task_id>/<image_id>.jpg (inside STORAGE_DIR)."""
    return objects.key("images", f"{task_id}/{image_id}{_ext(mime)}")


def annotation_snapshot_key(task_id: str, image_id: str) -> str:
    """annotations/<task_id>/<image_id>.json (inside STORAGE_DIR)."""
    return objects.key("annotations", f"{task_id}/{image_id}.json")


def write_annotation_snapshots(image_docs: list[dict]) -> None:
    """Copy the current boxes of each image to storage/annotations/ as JSON.

    PostgreSQL stays the source of truth (the app reads from it); these files are a
    readable copy per image for checking and archiving. Best effort: a failure
    here never undoes the import or the save.
    """
    if not image_docs:
        return
    store = get_store()
    by_image: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in image_docs]):
        by_image.setdefault(a["image_id"], []).append(a)
    for m in image_docs:
        doc = {
            "format": FORMAT_NAME, "version": FORMAT_VERSION, "task_id": m["task_id"],
            "image": {"id": m["_id"], "file_name": m["original_filename"], "width": m["width"], "height": m["height"],
                      "storage": m["storage"]},
            "annotations": [annotation_json(a) for a in by_image.get(m["_id"], [])],
        }
        try:
            store.put(annotation_snapshot_key(m["task_id"], m["_id"]), _dump(doc).encode("utf-8"), "application/json")
        except Exception:
            import logging
            logging.getLogger(__name__).warning("could not write annotation snapshot for %s", m["_id"], exc_info=True)


def _upload_images(zf, analysis: Analysis, task_id: str, user_id: int, request_id: str, first_order: int,
                  t, uploaded: list[str], progress=None) -> tuple[list[dict], list[dict]]:
    """Write every planned image to the storage folder; return (image documents, annotation documents) to insert.

    Keys of uploaded objects are appended to ``uploaded`` as they are written,
    so the caller can delete them if anything fails later.
    """
    store = get_store()
    image_docs, by_path = [], {}
    total = len(analysis.images) or 1
    for i, plan in enumerate(analysis.images):
        data = _read_bounded(zf, zf.getinfo(plan.entry or plan.path), settings.IMPORT_MAX_IMAGE_BYTES)
        if data is None or hashlib.sha256(data).hexdigest() != plan.sha256:
            raise ValueError(f"Ảnh {plan.path} đã thay đổi sau khi kiểm tra.")
        image_id = new_id()
        key = image_key(task_id, image_id, plan.mime_type)
        uploaded.append(key)
        store.put(key, data, plan.mime_type)
        image_docs.append({
            "_id": image_id, "task_id": task_id, "type": "image", "order": first_order + i,
            "original_filename": plan.filename[:255], "width": plan.width, "height": plan.height,
            "mime_type": plan.mime_type, "size_bytes": plan.size_bytes, "sha256": plan.sha256,
            "storage": objects.storage_ref(key), "job_id": None,
            "uploaded_by": user_id, "import_request_id": request_id, "created_at": t,
        })
        by_path[plan.path] = image_id
        if progress is not None:
            progress((i + 1) / total)
    anns = [
        repo.new_annotation_doc(task_id, by_path[a.image_path], n, a.kind, a.x1, a.y1, a.x2, a.y2,
                                a.transcription, user_id, "import", request_id, t, shape_type=a.shape_type, points=a.points,
                                attributes=a.attributes)
        for n, a in enumerate(analysis.annotations, start=1)
    ]
    return image_docs, anns


def import_into_task(zf, analysis: Analysis, task: dict, user_id: int, rq_id: str, progress=None) -> dict:
    """Import initial images and annotations into an empty task only.

    Stage files before taking the task lock so long uploads do not block
    progress/cancellation updates. Recheck emptiness under the same lock used
    by local upload, reserve orders, and insert all rows in one transaction.
    On failure, remove the staged image files.
    Returns {"images": n, "annotations": m}.
    """
    if not analysis.ok:
        raise ValueError("Gói ZIP không hợp lệ.")
    # Also validate direct callers that did not pass a task to analyze_archive.
    resolve_import_attributes(analysis, task)
    if not analysis.ok:
        raise ValueError(analysis.errors[0]["message"] if analysis.errors else "Invalid attributes.")
    task_id = task["_id"]
    if repo.count_images(task_id):
        raise repo.TaskHasImages("Task đã có ảnh, không thể import thêm ảnh mới.")
    if not analysis.images:
        raise ValueError("Gói ZIP không chứa ảnh JPG/PNG nào.")
    t = now()
    uploaded: list[str] = []
    try:
        # Use provisional zero-based orders while writing files. Do not reserve
        # database order numbers until the final locked transaction.
        image_docs, anns = _upload_images(zf, analysis, task_id, user_id, rq_id, 0, t, uploaded, progress)
        with transaction.atomic():
            repo.lock_empty_task(task_id)
            first = repo.reserve_image_orders(task_id, len(image_docs))
            for i, image in enumerate(image_docs):
                image["order"] = first + i
            repo.insert_image(image_docs)
            repo.insert_annotations(anns)
    except Exception:
        delete_quietly(uploaded)
        raise
    write_annotation_snapshots(image_docs)
    return {"images": len(image_docs), "annotations": len(anns)}


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------


def _num(v) -> int | float:
    f = round(float(v), 3)
    return int(f) if f.is_integer() else f


def _image_path(image: dict) -> str:
    base = posixpath.basename(image["original_filename"].replace("\\", "/")) or "image"
    return f"{IMAGES_PREFIX}{image['_id']}_{base}"


def annotation_json(a: dict, path: str | None = None) -> dict:
    entry = {"id": a["_id"]}
    if path is not None:
        entry["image_file_name"] = path
    entry["kind"] = a["kind"]
    if a.get("shape_type") == POLYGON:
        entry.update(shape_type=POLYGON, points=a["points"])
    entry["bbox"] = [_num(a["x1"]), _num(a["y1"]), _num(a["x2"] - a["x1"]), _num(a["y2"] - a["y1"])]
    if a["kind"] == Kind.OCR:
        entry["transcription"] = a.get("transcription") or ""
    entry["attributes"] = a.get("attributes", {})
    return entry


def _is_gt_job(job: dict | None) -> bool:
    return bool(job is not None and job.get("job_type") == JobType.GROUND_TRUTH)


def _scoped_images(task: dict, job: dict | None = None) -> list[dict]:
    if job is None:
        return repo.image_list(task["_id"])
    return repo.image_list(task["_id"], job_id=job["_id"])


def _build_doc(image_docs: list[dict], *, task: dict | None = None,
               is_ground_truth: bool = False, job_id: str | None = None) -> dict:
    by_image: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in image_docs],
                                  is_ground_truth=is_ground_truth, job_id=job_id):
        by_image.setdefault(a["image_id"], []).append(a)
    images, anns = [], []
    for m in image_docs:
        path = _image_path(m)
        images.append({"file_name": path, "width": m["width"], "height": m["height"]})
        anns.extend(annotation_json(a, path) for a in by_image.get(m["_id"], []))
    doc = {"format": FORMAT_NAME, "version": FORMAT_VERSION}
    doc.update(images=images, annotations=anns)
    if task is not None:
        doc["attributes"] = task.get("attributes", {})
    return doc


def _dump(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=2)


def export_annotations_json(task: dict, job: dict | None = None) -> bytes:
    """annotations.json only (no images): CVAT-style "Export annotations"."""
    is_gt = _is_gt_job(job)
    return _dump(_build_doc(
        _scoped_images(task, job),
        task=task,
        is_ground_truth=is_gt,
        job_id=job["_id"] if is_gt else None,
    )).encode("utf-8")


def export_dataset(task: dict, job: dict | None = None):
    """Build the export ZIP (images read from the storage folder); return an open temp file at position 0.

    Raises :class:`ExportTooLarge` if the images exceed ``EXPORT_MAX_BYTES``.
    """
    image_docs = _scoped_images(task, job)
    if settings.EXPORT_MAX_BYTES and sum(m["size_bytes"] for m in image_docs) > settings.EXPORT_MAX_BYTES:
        raise ExportTooLarge()
    is_gt = _is_gt_job(job)
    gt_job_id = job["_id"] if is_gt else None
    store = get_store()
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for m in image_docs:
            zf.writestr(_image_path(m), store.get(objects.key_of(m["storage"])))
        zf.writestr(ANNOTATIONS_FILE, _dump(_build_doc(
            image_docs, task=task, is_ground_truth=is_gt, job_id=gt_job_id,
        )))
    tmp.seek(0)
    return tmp


def build_coco(image_docs: list[dict], *, task: dict | None = None,
               is_ground_truth: bool = False, job_id: str | None = None) -> dict:
    """COCO 1.0 "instances" document, the way CVAT writes it (bbox = [x, y, w, h])."""
    cat_ids = {}
    categories = []

    def cat(name: str) -> int:
        key = name.lower()
        if key not in cat_ids:
            cat_ids[key] = len(categories) + 1
            categories.append({"id": cat_ids[key], "name": name, "supercategory": ""})
        return cat_ids[key]

    for kind in Kind.values:
        cat(kind)
    by_image: dict[str, list] = {}
    for a in repo.annotations_for([m["_id"] for m in image_docs],
                                  is_ground_truth=is_ground_truth, job_id=job_id):
        by_image.setdefault(a["image_id"], []).append(a)
    images, anns = [], []
    for i, m in enumerate(image_docs, start=1):
        images.append({"id": i, "width": m["width"], "height": m["height"],
                       "file_name": _image_path(m)[len(IMAGES_PREFIX):], "license": 0,
                       "flickr_url": "", "coco_url": "", "date_captured": 0})
        for a in by_image.get(m["_id"], []):
            w, h = _num(a["x2"] - a["x1"]), _num(a["y2"] - a["y1"])
            custom = a.get("attributes", {})
            attrs = {"occluded": False}
            attrs.update({k: v for k, v in custom.items() if k not in ("transcription", "text")})
            if a["kind"] == Kind.OCR:
                attrs["transcription"] = a.get("transcription") or ""
            anns.append({"id": len(anns) + 1, "image_id": i, "category_id": cat(a["kind"]),
                         "segmentation": [[v for point in a["points"] for v in point]] if a["shape_type"] == POLYGON else [], "area": _num(w * h), "bbox": [_num(a["x1"]), _num(a["y1"]), w, h],
                         "iscrowd": 0, "attributes": attrs,
                         "label_space_attributes": custom})
    doc = {"licenses": [{"name": "", "id": 0, "url": ""}],
            "info": {"contributor": "", "date_created": "", "description": "", "url": "", "version": "", "year": ""},
            "categories": categories, "images": images, "annotations": anns}
    if task is not None:
        doc["attribute_definitions"] = task.get("attributes", {})
    return doc


def export_archive(task: dict, fmt: str, save_images: bool, progress=None, job: dict | None = None):
    """CVAT "Export dataset": a ZIP in ``fmt``, with or without the images.

    Label Space 1.0 -> images/… + annotations.json
    COCO 1.0        -> images/… + annotations/instances_default.json
    CVAT 1.1, YOLO 1.1, Pascal VOC 1.1, ICDAR Localization 1.0, WiderFace 1.0 -> imports/formats.py
    ``job`` limits the export to that job's images (CVAT "Export job dataset").
    Returns an open temp file at position 0. Raises :class:`ExportTooLarge`.
    """
    image_docs = _scoped_images(task, job)
    if save_images and settings.EXPORT_MAX_BYTES and sum(m["size_bytes"] for m in image_docs) > settings.EXPORT_MAX_BYTES:
        raise ExportTooLarge()
    is_gt = _is_gt_job(job)
    gt_job_id = job["_id"] if is_gt else None
    store = get_store()
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        if fmt not in (FMT_LABEL_SPACE, FMT_COCO):
            from . import formats
            formats.write(fmt, zf, task, image_docs, save_images, store, progress,
                          is_ground_truth=is_gt, job_id=gt_job_id)
        elif save_images:
            for i, m in enumerate(image_docs, start=1):
                zf.writestr(_image_path(m), store.get(objects.key_of(m["storage"])))
                if progress is not None:
                    progress(i / (len(image_docs) or 1))
        if fmt == FMT_COCO:
            zf.writestr(COCO_EXPORT_FILE, _dump(build_coco(
                image_docs, task=task, is_ground_truth=is_gt, job_id=gt_job_id,
            )))
        elif fmt == FMT_LABEL_SPACE:
            zf.writestr(ANNOTATIONS_FILE, _dump(_build_doc(
                image_docs, task=task, is_ground_truth=is_gt, job_id=gt_job_id,
            )))
    tmp.seek(0)
    return tmp


# --------------------------------------------------------------------------
# Import annotations into an existing task or job ("Import annotations")
# --------------------------------------------------------------------------

_UUID_PREFIX = re.compile(
    r"^([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})_"
)


@dataclass
class _Resolved:
    path: str  # image id
    width: int
    height: int


def _resolver(image_docs: list[dict]):
    """Match annotation file names to images.

    1. ``<image-uuid>_<name>`` (our own export naming) -> that image.
    2. otherwise the original file name, only if exactly one image has it.
    """
    by_id = {m["_id"]: m for m in image_docs}
    by_name: dict[str, list[dict]] = {}
    for m in image_docs:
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


def _load_existing_annotations(raw: bytes | None, filename: str, result: Analysis) -> dict | None:
    if filename.lower().endswith(".xml"):
        from .formats import cvat_to_doc

        return cvat_to_doc(raw, "annotations.xml", result)
    if raw and filename.lower().endswith(".zip"):
        from .formats import cvat_to_doc

        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                entries = [info for info in zf.infolist() if info.orig_filename == "annotations.xml"]
                if len(entries) != 1:
                    result.error("archive", "missing_annotations", "ZIP cần đúng một annotations.xml ở thư mục gốc.")
                    return None
                data = _read_bounded(zf, entries[0], settings.IMPORT_MAX_JSON_BYTES)
                return cvat_to_doc(data, "annotations.xml", result)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
            result.error("archive", "invalid_zip", "Không đọc được tệp ZIP CVAT.")
            return None
    return _load_annotation_doc(raw, result)


def import_annotations(task: dict, user_id: int, raw: bytes | None, mode: str, job: dict | None = None,
                       *, filename: str = ""):
    """Validate and apply JSON or CVAT XML to a task or job.

    ``merge`` keeps existing annotations and skips exact duplicates;
    ``replace`` deletes the current annotations of the scope first. Nothing is
    written unless the whole file is valid. Returns (analysis, added, skipped, deleted).
    """
    image_docs = _scoped_images(task, job)
    result = Analysis()
    doc = _load_existing_annotations(raw, filename, result)
    if doc is not None:
        _validate_annotation_doc(
            doc, result, _resolver(image_docs),
            'Không tìm thấy ảnh "{}" trong ' + ("job này" if job is not None else "task")
            + " (hoặc có nhiều ảnh trùng tên).",
        )
    if result.ok:
        resolve_import_attributes(result, task)
    if not result.ok:
        return result, 0, 0, 0

    is_gt = _is_gt_job(job)
    gt_job_id = job["_id"] if is_gt else None
    ids = [m["_id"] for m in image_docs]
    existing: set = set()
    if mode == MODE_MERGE:
        existing = {
            repo.annotation_key(a["image_id"], a)
            for a in repo.annotations_for(ids, is_ground_truth=is_gt, job_id=gt_job_id)
        }
    t = now()
    fresh, skipped = [], 0
    for n, a in enumerate(result.annotations, start=1):
        docu = repo.new_annotation_doc(task["_id"], a.image_path, n, a.kind, a.x1, a.y1, a.x2, a.y2,
                                       a.transcription, user_id, "import", None, t, shape_type=a.shape_type, points=a.points,
                                       attributes=a.attributes, is_ground_truth=is_gt, job_id=gt_job_id)
        key = repo.annotation_key(a.image_path, docu)
        if key in existing:
            skipped += 1
            continue
        existing.add(key)
        fresh.append(docu)

    deleted = 0
    with transaction.atomic():
        if mode == MODE_REPLACE and ids:
            deleted = repo.delete_annotations(ids, is_ground_truth=is_gt, job_id=gt_job_id)
        if fresh:
            repo.insert_annotations(fresh)
        if is_gt and gt_job_id and (fresh or deleted):
            repo.invalidate_ground_truth(gt_job_id)
            repo.update_job(gt_job_id)
        repo.touch(task["_id"])
    if job is not None and not is_gt:
        refresh_job_status(job["_id"])
    if not is_gt:
        write_annotation_snapshots(image_docs)
    return result, len(fresh), skipped, deleted


# --------------------------------------------------------------------------
# Image editor: validate the boxes a user drew on ONE image
# --------------------------------------------------------------------------


def validate_image_annotations(image: dict, items, *, task: dict | None = None) -> Analysis:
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
        for key in ("attributes", "shape_type", "points"):
            if key in a:
                entry[key] = a[key]
        entries.append(entry)
    doc = {"format": FORMAT_NAME, "version": FORMAT_VERSION, "annotations": entries}
    target = _Resolved(image["_id"], image["width"], image["height"])
    _validate_annotation_doc(doc, result, lambda _name: target, "Không tìm thấy ảnh.")
    if task is not None and result.ok:
        resolve_import_attributes(result, task)
    return result
