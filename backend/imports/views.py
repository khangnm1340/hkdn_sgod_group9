"""Utility for packaging uploaded images and annotations into a ZIP archive."""

import os
import posixpath
import tempfile
import zipfile

from django.core.files import File


IMAGE_EXTS = (".jpg", ".jpeg", ".png")


def _zip_from_loose_files(files):
    """Pack uploaded images and an optional JSON file into a ZIP."""

    tmp = tempfile.SpooledTemporaryFile(
        max_size=32 * 1024 * 1024
    )

    json_seen = False

    try:
        with zipfile.ZipFile(
            tmp,
            "w",
            zipfile.ZIP_STORED
        ) as zf:

            for f in files:

                base = posixpath.basename(
                    f.name.replace("\\", "/")
                )

                ext = os.path.splitext(base)[1].lower()

                if ext in IMAGE_EXTS:
                    zf.writestr(
                        f"images/{base}",
                        f.read()
                    )

                elif ext == ".json":

                    if json_seen:
                        raise ValueError(
                            "Chỉ được chọn một tệp annotations .json."
                        )

                    json_seen = True

                    zf.writestr(
                        "annotations.json",
                        f.read()
                    )

                else:
                    raise ValueError(
                        f'Tệp "{base}" không được hỗ trợ: '
                        "chỉ nhận ảnh JPG/PNG và một tệp JSON."
                    )

        tmp.seek(0)

        annotation_file = next(
            (
                f.name
                for f in files
                if os.path.splitext(f.name)[1].lower() == ".json"
            ),
            None
        )

        display_base = annotation_file or files[0].name

        name = (
            display_base
            if len(files) == 1
            else f"{display_base} (+{len(files) - 1} tệp)"
        )

        return File(tmp, name=name), name

    except Exception:
        tmp.close()
        raise