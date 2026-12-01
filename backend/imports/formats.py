"""Dataset formats besides Label Space / COCO, following CVAT's own exporters.

Layouts (what CVAT writes for a project with images):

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

Every parser turns its files into the internal document
``{"images": [...], "annotations": [{image_file_name, kind, label, bbox, transcription?}]}``
and hands it to the same validator as Label Space, so the rules (box inside the
image, label in the project, …) are identical for every format.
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
ALL_FORMATS = (S.FMT_LABEL_SPACE, S.FMT_COCO, FMT_CVAT, FMT_YOLO, FMT_VOC)

EXPECTED = {
    S.FMT_LABEL_SPACE: "annotations.json",
    S.FMT_COCO: "annotations/instances_*.json",
    FMT_CVAT: "annotations.xml",
    FMT_YOLO: "obj.names + obj_train_data/*.txt",
    FMT_VOC: "Annotations/*.xml",
}

_VOC_XML = re.compile(r"^annotations/[^/]+\.xml$", re.IGNORECASE)
_VOC_AUX = re.compile(r"^(imagesets/.+\.txt|labelmap\.txt)$", re.IGNORECASE)
_YOLO_AUX = {"obj.data", "train.txt", "valid.txt", "test.txt"}


def role(fmt: str, name: str) -> str | None:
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
    e = {"image_file_name": file_name, "kind": kind, "label": label, "bbox": bbox}
    if kind == Kind.OCR:
        e["transcription"] = text or ""
    return e


def _validate(zf, doc: dict, loc: str, result) -> None:
    resolve, known = S._zip_resolver(zf, result)
    S._validate_annotation_doc(doc, result, resolve, 'Không tìm thấy tệp ảnh "{}" trong gói ZIP.', known=known, loc=loc)


def _parse_cvat(zf, ann_infos, result) -> None:
    if not ann_infos:
        result.error("archive", "missing_annotations", "Format CVAT 1.1 cần tệp annotations.xml trong ZIP.")
        return
    for name, info in ann_infos:
        root = _xml(zf, info, name, result)
        if root is None:
            continue
        images, anns, skipped = [], [], 0
        for img in root.iter("image"):
            fname = img.get("name", "")
            images.append({"file_name": fname, "width": int(_num(img.get("width")) or 0),
                           "height": int(_num(img.get("height")) or 0)})
            for box in img.findall("box"):
                attrs = {a.get("name"): (a.text or "") for a in box.findall("attribute")}
                anns.append(_entry(fname, box.get("label", ""), _num(box.get("xtl")), _num(box.get("ytl")),
                                   _num(box.get("xbr")), _num(box.get("ybr")),
                                   attrs.get("transcription", attrs.get("text"))))
            skipped += sum(1 for c in img if c.tag in ("polygon", "polyline", "points", "mask", "ellipse", "cuboid"))
        if skipped:
            result.warn(name, "skipped_shapes", f"Bỏ qua {skipped} hình không phải box (polygon, points…).")
        _validate(zf, {"images": images, "annotations": anns}, name, result)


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


def parse(fmt: str, zf, ann_infos, result) -> None:
    {FMT_CVAT: _parse_cvat, FMT_VOC: _parse_voc, FMT_YOLO: _parse_yolo}[fmt](zf, ann_infos, result)


# ------------------------------------------------------------------ export


def _boxes(media: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for a in S.repo.annotations_for([m["_id"] for m in media]):
        out.setdefault(a["media_id"], []).append(a)
    return out


def _label_names(labels: list[dict], by_media: dict) -> list[str]:
    names = [lbl["name"] for lbl in labels]
    low = {n.lower() for n in names}
    for anns in by_media.values():
        for a in anns:
            n = a.get("label") or a["kind"]
            if n.lower() not in low:
                low.add(n.lower())
                names.append(n)
    return names


def _f(v) -> str:
    return f"{round(float(v), 2):g}"


def write(fmt: str, zf, dataset: dict, media: list[dict], labels: list[dict], save_images: bool, store, progress) -> None:
    """Write ``media`` (and their boxes) into the open export ZIP in ``fmt``."""
    by_media = _boxes(media)
    names = _label_names(labels, by_media)
    file_of = {m["_id"]: S._image_path(m)[len(S.IMAGES_PREFIX):] for m in media}

    def put_image(i: int, m: dict, path: str) -> None:
        if save_images:
            zf.writestr(path, store.get(key_of(m["storage"])))
            if progress is not None:
                progress(i / (len(media) or 1))

    if fmt == FMT_CVAT:
        color = {lbl["name"].lower(): lbl.get("color", "#000000") for lbl in labels}
        out = ['<?xml version="1.0" encoding="utf-8"?>', "<annotations>", "  <version>1.1</version>",
               "  <meta>", "    <project>", f"      <name>{escape(dataset['name'])}</name>", "      <labels>"]
        for n in names:
            out += ["        <label>", f"          <name>{escape(n)}</name>",
                    f"          <color>{color.get(n.lower(), '#000000')}</color>", "          <type>rectangle</type>",
                    "          <attributes>" + ("<attribute><name>transcription</name><mutable>False</mutable>"
                                                "<input_type>text</input_type><default_value></default_value>"
                                                "<values></values></attribute>" if S.kind_for_label(n) == Kind.OCR else "")
                    + "</attributes>", "        </label>"]
        out += ["      </labels>", "    </project>", "  </meta>"]
        for i, m in enumerate(media, start=1):
            put_image(i, m, S.IMAGES_PREFIX + file_of[m["_id"]])
            out.append(f'  <image id="{i - 1}" name="{escape(file_of[m["_id"]], {chr(34): "&quot;"})}" '
                       f'width="{m["width"]}" height="{m["height"]}">')
            for a in by_media.get(m["_id"], []):
                lab = escape(a.get("label") or a["kind"], {chr(34): "&quot;"})
                box = (f'    <box label="{lab}" source="manual" occluded="0" xtl="{_f(a["x1"])}" ytl="{_f(a["y1"])}" '
                       f'xbr="{_f(a["x2"])}" ybr="{_f(a["y2"])}" z_order="0"')
                if a["kind"] == Kind.OCR:
                    out += [box + ">", f'      <attribute name="transcription">{escape(a.get("transcription") or "")}</attribute>',
                            "    </box>"]
                else:
                    out.append(box + "></box>")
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
                lines.append(f'{idx[(a.get("label") or a["kind"]).lower()]} {(a["x1"] + w / 2) / W:.6f} '
                             f'{(a["y1"] + h / 2) / H:.6f} {w / W:.6f} {h / H:.6f}')
            zf.writestr(posixpath.splitext(path)[0] + ".txt", "\n".join(lines) + ("\n" if lines else ""))
        zf.writestr("train.txt", "\n".join(train) + "\n")
    elif fmt == FMT_VOC:
        color = {lbl["name"].lower(): lbl.get("color", "#000000") for lbl in labels}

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
                objs.append(f"  <object><name>{escape(a.get('label') or a['kind'])}</name><pose>Unspecified</pose>"
                            "<truncated>0</truncated><difficult>0</difficult><occluded>0</occluded>"
                            f"<bndbox><xmin>{_f(a['x1'])}</xmin><ymin>{_f(a['y1'])}</ymin>"
                            f"<xmax>{_f(a['x2'])}</xmax><ymax>{_f(a['y2'])}</ymax></bndbox>{attrs}</object>")
            zf.writestr(f"Annotations/{stem}.xml",
                        f"<annotation>\n  <folder></folder>\n  <filename>{escape(fname)}</filename>\n"
                        "  <source><database>Unknown</database><annotation>Unknown</annotation><image>Unknown</image></source>\n"
                        f"  <size><width>{m['width']}</width><height>{m['height']}</height><depth>3</depth></size>\n"
                        "  <segmented>0</segmented>\n" + "\n".join(objs) + ("\n" if objs else "") + "</annotation>\n")
        zf.writestr("ImageSets/Main/default.txt", "\n".join(stems) + "\n")
