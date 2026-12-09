"""Dataset formats besides Label Space / COCO, following CVAT's own exporters.

Layouts (what CVAT writes for a task with images):

* **CVAT 1.1** ("CVAT for images 1.1")::

      annotations.xml         <annotations><version>1.1</version><meta>…<labels>…</labels></meta>
                              <image id name width height><box label xtl ytl xbr ybr>
                              <attribute name="transcription">…</attribute></box></image>
      images/<file>

* **YOLO 1.1**::

      obj.names               one label per line (line index = class id)
      obj.data, train.txt     bookkeeping (ignored on import)
      obj_train_data/<img>    + <img stem>.txt: "class x_center y_center width height" (0..1)

* **Pascal VOC 1.1**::

      Annotations/<stem>.xml  <annotation><filename/><size><width/><height/></size>
                              <object><name/><bndbox><xmin/><ymin/><xmax/><ymax/></bndbox>
                              <attributes><attribute><name/><value/></attribute></attributes></object>
      JPEGImages/<img>, ImageSets/Main/default.txt, labelmap.txt

* **ICDAR Localization 1.0** (text detection + transcription, for OCR)::

      images/default/<img>
      text_localization/default/gt_<img stem>.txt
                              one box per line: "x1,y1,x2,y2,"text"" (ICDAR 2013)
                              or "x1,y1,x2,y2,x3,y3,x4,y4,text" (ICDAR 2015, read as its bounding box)
                              ICDAR boxes map to kind "ocr".

* **WiderFace 1.0** (face detection)::

      WIDER_<subset>/images/<img>
      wider_face_split/wider_face_<subset>_bbx_gt.txt
                              <image path>\n<count>\n"x y w h blur expression illumination invalid occlusion pose" × count
                              (count 0 is followed by one line of zeros); every box is a "face".

Every parser turns its files into the internal document
``{"images": [...], "annotations": [{image_file_name, kind, bbox, transcription?}]}``
and hands it to the same validator as Label Space, so the rules (box inside the
image and OCR transcription) are identical for every format.
YOLO has no attributes, so OCR text is empty after a YOLO round trip.
"""

from __future__ import annotations

import posixpath
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from django.conf import settings

from datasets.constants import Kind
from store.objects import key_of

from . import services as S

FMT_AUTO = "auto"
FMT_CVAT = "CVAT 1.1"
FMT_YOLO = "YOLO 1.1"
FMT_VOC = "Pascal VOC 1.1"
FMT_ICDAR = "ICDAR Localization 1.0"
FMT_WIDER = "WiderFace 1.0"
ALL_FORMATS = (S.FMT_LABEL_SPACE, S.FMT_COCO, FMT_CVAT, FMT_YOLO, FMT_VOC, FMT_ICDAR, FMT_WIDER)
ICDAR_LABEL = "text"  # ICDAR files carry no label names
WIDER_LABEL = Kind.FACE

EXPECTED = {
    S.FMT_LABEL_SPACE: "annotations.json",
    S.FMT_COCO: "annotations/instances_*.json",
    FMT_CVAT: "annotations.xml",
    FMT_YOLO: "obj.names + obj_train_data/*.txt",
    FMT_VOC: "Annotations/*.xml",
    FMT_ICDAR: "text_localization/<subset>/gt_<ảnh>.txt",
    FMT_WIDER: "wider_face_split/wider_face_<subset>_bbx_gt.txt",
}

_VOC_XML = re.compile(r"^annotations/[^/]+\.xml$", re.IGNORECASE)
_VOC_AUX = re.compile(r"^(imagesets/.+\.txt|labelmap\.txt)$", re.IGNORECASE)
_YOLO_AUX = {"obj.data", "train.txt", "valid.txt", "test.txt"}
_ICDAR_GT = re.compile(r"(^|/)gt_[^/]+\.txt$", re.IGNORECASE)
_WIDER_GT = re.compile(r"(^|/)wider_face_[^/]+_bbx_gt\.txt$", re.IGNORECASE)
_WIDER_AUX = re.compile(r"(^|/)wider_face_split/[^/]+\.(txt|mat)$", re.IGNORECASE)


def archive_entry_type(fmt: str, name: str) -> str | None:
    """"ann" for an annotation file of ``fmt``, "aux" for a file to skip, else None."""
    low = name.lower()
    if fmt == S.FMT_LABEL_SPACE:
        return "ann" if name == S.ANNOTATIONS_FILE else None
    if fmt == S.FMT_COCO:
        return "ann" if S.COCO_JSON.match(name) else None
    if fmt == FMT_CVAT:
        return "ann" if low == "annotations.xml" else None
    if fmt == FMT_VOC:
        if _VOC_XML.match(name):
            return "ann"
        return "aux" if _VOC_AUX.match(name) else None
    if fmt == FMT_YOLO:
        if low == "obj.names" or (low.endswith(".txt") and "/" in low):
            return "ann"
        return "aux" if low in _YOLO_AUX else None
    if fmt == FMT_ICDAR:
        return "ann" if _ICDAR_GT.search(name) else None
    if fmt == FMT_WIDER:
        if _WIDER_GT.search(name):
            return "ann"
        return "aux" if _WIDER_AUX.search(name) else None
    return None


def detect(names: list[str]) -> str:
    """Pick the format from the file names (CVAT's importers are chosen by hand; this is a convenience)."""
    low = {n.lower() for n in names}
    if "annotations.xml" in low:
        return FMT_CVAT
    if any(_VOC_XML.match(n) for n in names):
        return FMT_VOC
    if "obj.names" in low:
        return FMT_YOLO
    if any(_WIDER_GT.search(n) for n in names):
        return FMT_WIDER
    if any(_ICDAR_GT.search(n) for n in names):
        return FMT_ICDAR
    if any(S.COCO_JSON.match(n) for n in names):
        return S.FMT_COCO
    return S.FMT_LABEL_SPACE  # annotations.json, or images only


# ------------------------------------------------------------------ import


def _xml(zf, info, loc: str, result) -> ET.Element | None:
    raw = S._read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES)
    if raw is None:
        result.error(loc, "xml_too_large", f"{loc} vượt giới hạn dung lượng.")
        return None
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:  # no DTDs: blocks entity-expansion bombs
        result.error(loc, "invalid_xml", f"{loc} chứa DOCTYPE/ENTITY, không được hỗ trợ.")
        return None
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        result.error(loc, "invalid_xml", f"{loc} không phải XML hợp lệ ({exc}).")
        return None


def _num(text) -> float | None:
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return None


def _entry(file_name: str, label: str, x1, y1, x2, y2, text: str | None) -> dict:
    kind = S.kind_for_label(label)
    bbox = None if None in (x1, y1, x2, y2) else [x1, y1, x2 - x1, y2 - y1]
    e = {"image_file_name": file_name, "kind": kind, "bbox": bbox}
    if kind == Kind.OCR:
        e["transcription"] = text or ""
    return e


def _validate(zf, doc: dict, loc: str, result) -> None:
    resolve, known = S._zip_resolver(zf, result)
    S._validate_annotation_doc(doc, result, resolve, 'Không tìm thấy tệp ảnh "{}" trong gói ZIP.', known=known, loc=loc)


def cvat_to_doc(raw: bytes | None, loc: str, result) -> dict | None:
    if not raw or b"<!DOCTYPE" in raw or b"<!ENTITY" in raw or b"\0" in raw:
        result.error(loc, "invalid_xml", "Cần annotations.xml UTF-8, không chứa DOCTYPE hoặc ENTITY.")
        return None
    try:
        root = ET.fromstring(raw.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeDecodeError):
        result.error(loc, "invalid_xml", "annotations.xml không hợp lệ.")
        return None
    if root.tag != "annotations" or root.find("track") is not None:
        result.error(loc, "invalid_format", "MVP dùng CVAT cho ảnh tĩnh với rectangle và polygon.")
        return None
    images, annotations = [], []
    for image in root.findall("image"):
        name = image.get("name", "")
        try:
            width, height = int(image.get("width", "")), int(image.get("height", ""))
        except ValueError:
            result.error(loc, "invalid_image_entry", f"Kích thước ảnh {name!r} không hợp lệ.")
            continue
        images.append({"file_name": name, "width": width, "height": height})
        for shape in image:
            label = shape.get("label", "")
            if shape.tag not in ("box", "polygon") or not label.strip():
                result.error(name, "unsupported_shape", "MVP chỉ hỗ trợ box và polygon có loại.")
                continue
            if label.strip().lower() not in (*Kind.values, "text"):
                result.error(name, "invalid_kind", f"Không hỗ trợ loại CVAT {label!r}. Dùng face, ocr hoặc text.")
                continue
            attrs = {a.get("name"): a.text or "" for a in shape.findall("attribute")}
            text = attrs.get("transcription", attrs.get("text"))
            if shape.tag == "box":
                annotations.append(_entry(name, label, *(_num(shape.get(k)) for k in ("xtl", "ytl", "xbr", "ybr")), text))
            else:
                polygon = _entry(name, label, None, None, None, None, text)
                polygon.update(shape_type="polygon", points=[
                    [_num(value) for value in point.split(",")]
                    for point in shape.get("points", "").split(";")
                ])
                annotations.append(polygon)
    return {"images": images, "annotations": annotations}


def _parse_cvat(zf, ann_infos, result) -> None:
    if len(ann_infos) != 1:
        result.error("archive", "missing_annotations", "Format CVAT 1.1 cần đúng một tệp annotations.xml.")
        return
    name, info = ann_infos[0]
    data = S._read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES)
    doc = cvat_to_doc(data, name, result)
    if doc is not None:
        _validate(zf, doc, name, result)


def _parse_voc(zf, ann_infos, result) -> None:
    if not ann_infos:
        result.error("archive", "missing_annotations", "Format Pascal VOC 1.1 cần thư mục Annotations/*.xml trong ZIP.")
        return
    images, anns = [], []
    for name, info in ann_infos:
        root = _xml(zf, info, name, result)
        if root is None:
            continue
        stem = posixpath.splitext(posixpath.basename(name))[0]
        fname = (root.findtext("filename") or "").strip() or stem
        if "/" not in fname:
            fname = f"JPEGImages/{fname}"
        size = root.find("size")
        if size is not None:
            images.append({"file_name": fname, "width": int(_num(size.findtext("width")) or 0),
                           "height": int(_num(size.findtext("height")) or 0)})
        for obj in root.findall("object"):
            label = (obj.findtext("name") or "").strip()
            if label == "background":
                continue
            bb = obj.find("bndbox")
            if bb is None:
                result.error(name, "invalid_bbox", f'Object "{label}" thiếu <bndbox>.')
                continue
            attrs = {(a.findtext("name") or ""): (a.findtext("value") or "") for a in obj.iter("attribute")}
            anns.append(_entry(fname, label, _num(bb.findtext("xmin")), _num(bb.findtext("ymin")),
                               _num(bb.findtext("xmax")), _num(bb.findtext("ymax")),
                               attrs.get("transcription", attrs.get("text"))))
    _validate(zf, {"images": images, "annotations": anns}, "Annotations", result)


def _parse_yolo(zf, ann_infos, result) -> None:
    names_info = next((i for n, i in ann_infos if n.lower() == "obj.names"), None)
    if names_info is None:
        result.error("archive", "missing_annotations", "Format YOLO 1.1 cần tệp obj.names trong ZIP.")
        return
    raw = S._read_bounded(zf, names_info, settings.IMPORT_MAX_JSON_BYTES) or b""
    classes = [ln.strip() for ln in raw.decode("utf-8", "replace").splitlines() if ln.strip()]
    by_stem = {posixpath.splitext(img.path)[0].lower(): img for img in result.images}
    anns = []
    for name, info in ann_infos:
        if info is names_info:
            continue
        img = by_stem.get(posixpath.splitext(name)[0].lower())
        if img is None:
            result.error(name, "missing_image", f'Không có ảnh cùng tên cho tệp nhãn "{name}".')
            continue
        text = (S._read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES) or b"").decode("utf-8", "replace")
        for i, line in enumerate(text.splitlines(), start=1):
            parts = line.split()
            if not parts:
                continue
            vals = [_num(p) for p in parts[1:5]]
            cls = _num(parts[0])
            if len(parts) != 5 or None in vals or cls is None or not float(cls).is_integer() \
                    or not 0 <= int(cls) < len(classes):
                result.error(f"{name}:{i}", "invalid_line",
                             f'Dòng YOLO không hợp lệ: "{line.strip()[:60]}" (cần "class xc yc w h", class < {len(classes)}).')
                continue
            xc, yc, w, h = vals
            W, H = img.width, img.height
            x1 = min(max((xc - w / 2) * W, 0.0), W)
            y1 = min(max((yc - h / 2) * H, 0.0), H)
            x2 = min(max((xc + w / 2) * W, 0.0), W)
            y2 = min(max((yc + h / 2) * H, 0.0), H)
            anns.append(_entry(img.path, classes[int(cls)], round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3), None))
    _validate(zf, {"annotations": anns}, "obj_train_data", result)


def _icdar_line(line: str) -> tuple[list[float], str] | None:
    """``x1,y1,x2,y2,"text"`` or ``x1,y1,…,x4,y4,text`` (commas or spaces) -> (bbox, text)."""
    line = line.strip().lstrip("\ufeff")
    sep = "," if "," in line else None
    for n in (8, 4):
        parts = line.split(sep, n)
        if len(parts) < n:
            continue
        nums = [_num(p) for p in parts[:n]]
        if None in nums:
            continue
        text = parts[n].strip() if len(parts) > n else ""
        if len(text) >= 2 and text[0] == text[-1] == '"':
            text = text[1:-1].replace('\\"', '"')
        xs, ys = nums[0::2], nums[1::2]
        return [min(xs), min(ys), max(xs), max(ys)], text
    return None


def _parse_icdar(zf, ann_infos, result) -> None:
    if not ann_infos:
        result.error("archive", "missing_annotations",
                     "Format ICDAR Localization 1.0 cần tệp text_localization/<subset>/gt_<ảnh>.txt trong ZIP.")
        return
    by_stem: dict[str, list] = {}
    for img in result.images:
        by_stem.setdefault(posixpath.splitext(img.filename)[0].lower(), []).append(img)
    anns = []
    for name, info in ann_infos:
        stem = posixpath.splitext(posixpath.basename(name))[0][3:].lower()  # gt_<stem>.txt
        imgs = by_stem.get(stem) or []
        if len(imgs) != 1:
            result.error(name, "missing_image" if not imgs else "ambiguous_image",
                         f'Không xác định được ảnh cho "{name}" (cần đúng 1 ảnh tên "{stem}.jpg/.png").')
            continue
        img = imgs[0]
        text = (S._read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES) or b"").decode("utf-8", "replace")
        for i, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            parsed = _icdar_line(line)
            if parsed is None:
                result.error(f"{name}:{i}", "invalid_line",
                             f'Dòng ICDAR không hợp lệ: "{line.strip()[:60]}" (cần "x1,y1,x2,y2,\"chữ\"" '
                             'hoặc 8 tọa độ + chữ).')
                continue
            (x1, y1, x2, y2), words = parsed
            anns.append(_entry(img.path, ICDAR_LABEL, x1, y1, x2, y2, words))
    _validate(zf, {"annotations": anns}, "text_localization", result)


def _parse_wider(zf, ann_infos, result) -> None:
    gts = [(n, i) for n, i in ann_infos if _WIDER_GT.search(n)]
    if not gts:
        result.error("archive", "missing_annotations",
                     "Format WiderFace 1.0 cần tệp wider_face_split/wider_face_<subset>_bbx_gt.txt trong ZIP.")
        return
    by_path = {img.path.lower(): img for img in result.images}

    def find_image(rel: str):
        rel = rel.strip().replace("\\", "/").lstrip("/").lower()
        hits = [img for p, img in by_path.items() if p == rel or p.endswith("/" + rel)]
        return hits[0] if len(hits) == 1 else None

    anns, skipped = [], 0
    for name, info in gts:
        lines = (S._read_bounded(zf, info, settings.IMPORT_MAX_JSON_BYTES) or b"").decode("utf-8", "replace").splitlines()
        k = 0
        while k < len(lines):
            path = lines[k].strip()
            k += 1
            if not path:
                continue
            count = _num(lines[k]) if k < len(lines) else None
            if count is None or not float(count).is_integer() or count < 0:
                result.error(f"{name}:{k + 1}", "invalid_line", f'Sau dòng ảnh "{path[:60]}" phải là số khuôn mặt.')
                break
            k += 1
            count = int(count)
            rows = lines[k:k + max(count, 1)] if count else []
            if count == 0 and k < len(lines) and len(lines[k].split()) >= 4 and _num(lines[k].split()[0]) is not None:
                k += 1  # "0" is followed by one line of zeros
            k += count
            img = find_image(path)
            if img is None:
                result.error(name, "missing_image", f'Không tìm thấy ảnh "{path}" trong gói ZIP.')
                continue
            for j, row in enumerate(rows, start=1):
                vals = [_num(v) for v in row.split()[:4]]
                if len(vals) < 4 or None in vals:
                    result.error(f"{name}:{path}#{j}", "invalid_line", f'Dòng khuôn mặt không hợp lệ: "{row.strip()[:60]}".')
                    continue
                x, y, w, h = vals
                if w <= 0 or h <= 0:
                    skipped += 1  # WIDER FACE has a few zero-size boxes: CVAT skips them as well
                    continue
                anns.append(_entry(img.path, WIDER_LABEL, x, y, x + w, y + h, None))
    if skipped:
        result.warn("wider_face_split", "skipped_boxes", f"Bỏ qua {skipped} khung có chiều rộng/cao bằng 0.")
    _validate(zf, {"annotations": anns}, "wider_face_split", result)


def parse(fmt: str, zf, ann_infos, result) -> None:
    {FMT_CVAT: _parse_cvat, FMT_VOC: _parse_voc, FMT_YOLO: _parse_yolo,
     FMT_ICDAR: _parse_icdar, FMT_WIDER: _parse_wider}[fmt](zf, ann_infos, result)


# ------------------------------------------------------------------ export


def _boxes(media: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for a in S.repo.annotations_for([m["_id"] for m in media]):
        out.setdefault(a["image_id"], []).append(a)
    return out


def _f(v) -> str:
    return f"{round(float(v), 2):g}"


def write(fmt: str, zf, dataset: dict, media: list[dict], save_images: bool, store, progress) -> None:
    """Write ``media`` (and their boxes) into the open export ZIP in ``fmt``."""
    by_media = _boxes(media)
    names = list(Kind.values)
    file_of = {m["_id"]: S._image_path(m)[len(S.IMAGES_PREFIX):] for m in media}

    def put_image(i: int, m: dict, path: str) -> None:
        if save_images:
            zf.writestr(path, store.get(key_of(m["storage"])))
            if progress is not None:
                progress(i / (len(media) or 1))

    if fmt == FMT_CVAT:
        color = {Kind.OCR: "#d97706", Kind.FACE: "#2563eb"}
        out = ['<?xml version="1.0" encoding="utf-8"?>', "<annotations>", "  <version>1.1</version>",
               "  <meta>", "    <task>", f"      <name>{escape(dataset['name'])}</name>", "      <labels>"]
        for n in names:
            out += ["        <label>", f"          <name>{escape(n)}</name>",
                    f"          <color>{color.get(n.lower(), '#000000')}</color>", "          <type>any</type>",
                    "          <attributes>" + ("<attribute><name>transcription</name><mutable>False</mutable>"
                                                "<input_type>text</input_type><default_value></default_value>"
                                                "<values></values></attribute>" if S.kind_for_label(n) == Kind.OCR else "")
                    + "</attributes>", "        </label>"]
        out += ["      </labels>", "    </task>", "  </meta>"]
        for i, m in enumerate(media, start=1):
            put_image(i, m, S.IMAGES_PREFIX + file_of[m["_id"]])
            out.append(f'  <image id="{i - 1}" name="{escape(file_of[m["_id"]], {chr(34): "&quot;"})}" '
                       f'width="{m["width"]}" height="{m["height"]}">')
            for a in by_media.get(m["_id"], []):
                if a["shape_type"] == "polygon":
                    tag = "polygon"
                    points = ";".join(f"{x!r},{y!r}" for x, y in a["points"])
                    geometry = f'points="{points}"'
                else:
                    tag = "box"
                    geometry = f'xtl="{a["x1"]!r}" ytl="{a["y1"]!r}" xbr="{a["x2"]!r}" ybr="{a["y2"]!r}"'
                out.append(f'    <{tag} label="{a["kind"]}" source="manual" occluded="0" {geometry} z_order="0">')
                if a["kind"] == Kind.OCR:
                    content = escape(a.get("transcription") or "", {"\r": "&#13;"})
                    out.append(f'      <attribute name="transcription">{content}</attribute>')
                out.append(f"    </{tag}>")
            out.append("  </image>")
        out.append("</annotations>")
        zf.writestr("annotations.xml", "\n".join(out) + "\n")
    elif fmt == FMT_YOLO:
        idx = {n.lower(): k for k, n in enumerate(names)}
        zf.writestr("obj.names", "\n".join(names) + "\n")
        zf.writestr("obj.data", f"classes = {len(names)}\ntrain = data/train.txt\nnames = data/obj.names\nbackup = backup/\n")
        train = []
        for i, m in enumerate(media, start=1):
            path = f"obj_train_data/{file_of[m['_id']]}"
            put_image(i, m, path)
            train.append(f"data/{path}")
            W, H = m["width"], m["height"]
            lines = []
            for a in by_media.get(m["_id"], []):
                w, h = a["x2"] - a["x1"], a["y2"] - a["y1"]
                lines.append(f'{idx[(a["kind"]).lower()]} {(a["x1"] + w / 2) / W:.6f} '
                             f'{(a["y1"] + h / 2) / H:.6f} {w / W:.6f} {h / H:.6f}')
            zf.writestr(posixpath.splitext(path)[0] + ".txt", "\n".join(lines) + ("\n" if lines else ""))
        zf.writestr("train.txt", "\n".join(train) + "\n")
    elif fmt == FMT_VOC:
        color = {Kind.OCR: "#d97706", Kind.FACE: "#2563eb"}

        def rgb(h: str) -> str:
            h = h.lstrip("#")
            return ",".join(str(int(h[k:k + 2], 16)) for k in (0, 2, 4)) if len(h) == 6 else "0,0,0"

        zf.writestr("labelmap.txt", "# label:color_rgb:parts:actions\nbackground:0,0,0::\n"
                    + "".join(f"{n}:{rgb(color.get(n.lower(), '#000000'))}::\n" for n in names))
        stems = []
        for i, m in enumerate(media, start=1):
            fname = file_of[m["_id"]]
            put_image(i, m, f"JPEGImages/{fname}")
            stem = posixpath.splitext(fname)[0]
            stems.append(stem)
            objs = []
            for a in by_media.get(m["_id"], []):
                attrs = ""
                if a["kind"] == Kind.OCR:
                    attrs = ("<attributes><attribute><name>transcription</name><value>"
                             f"{escape(a.get('transcription') or '')}</value></attribute></attributes>")
                objs.append(f"  <object><name>{escape(a['kind'])}</name><pose>Unspecified</pose>"
                            "<truncated>0</truncated><difficult>0</difficult><occluded>0</occluded>"
                            f"<bndbox><xmin>{_f(a['x1'])}</xmin><ymin>{_f(a['y1'])}</ymin>"
                            f"<xmax>{_f(a['x2'])}</xmax><ymax>{_f(a['y2'])}</ymax></bndbox>{attrs}</object>")
            zf.writestr(f"Annotations/{stem}.xml",
                        f"<annotation>\n  <folder></folder>\n  <filename>{escape(fname)}</filename>\n"
                        "  <source><database>Unknown</database><annotation>Unknown</annotation><image>Unknown</image></source>\n"
                        f"  <size><width>{m['width']}</width><height>{m['height']}</height><depth>3</depth></size>\n"
                        "  <segmented>0</segmented>\n" + "\n".join(objs) + ("\n" if objs else "") + "</annotation>\n")
        zf.writestr("ImageSets/Main/default.txt", "\n".join(stems) + "\n")
    elif fmt == FMT_ICDAR:
        # OCR boxes only (ICDAR is a text format); face boxes are not written
        for i, m in enumerate(media, start=1):
            fname = file_of[m["_id"]]
            put_image(i, m, f"images/default/{fname}")
            lines = []
            for a in by_media.get(m["_id"], []):
                if a["kind"] != Kind.OCR:
                    continue
                words = (a.get("transcription") or "").replace('"', '\\"')
                lines.append(f'{_f(a["x1"])},{_f(a["y1"])},{_f(a["x2"])},{_f(a["y2"])},"{words}"')
            stem = posixpath.splitext(posixpath.basename(fname))[0]
            zf.writestr(f"text_localization/default/gt_{stem}.txt", "\n".join(lines) + ("\n" if lines else ""))
    elif fmt == FMT_WIDER:
        # face boxes only; "x y w h blur expression illumination invalid occlusion pose"
        out = []
        for i, m in enumerate(media, start=1):
            fname = file_of[m["_id"]]
            put_image(i, m, f"WIDER_train/images/{fname}")
            faces = [a for a in by_media.get(m["_id"], []) if a["kind"] == Kind.FACE]
            out += [fname, str(len(faces))]
            out += [f'{_f(a["x1"])} {_f(a["y1"])} {_f(a["x2"] - a["x1"])} {_f(a["y2"] - a["y1"])} 0 0 0 0 0 0'
                    for a in faces] or ["0 0 0 0 0 0 0 0 0 0"]
        zf.writestr("wider_face_split/wider_face_train_bbx_gt.txt", "\n".join(out) + "\n")
