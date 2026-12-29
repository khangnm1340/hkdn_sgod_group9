"""LaTeX-OCR ONNX wrapper quanh RapidLaTeXOCR (cùng checkpoint pix2tex)."""

from __future__ import annotations

import io
import os
from pathlib import Path

from PIL import Image

MODEL_DIR = Path(os.environ.get("ONNX_MODEL_DIR", Path(__file__).resolve().parent / "models"))


class LatexOcrOnnx:
    def __init__(self, model_dir: Path | None = None):
        from rapid_latex_ocr import LaTeXOCR

        model_dir = Path(model_dir or MODEL_DIR)
        self.model = LaTeXOCR(
            image_resizer_path=model_dir / "image_resizer.onnx",
            encoder_path=model_dir / "encoder.onnx",
            decoder_path=model_dir / "decoder.onnx",
            tokenizer_json=model_dir / "tokenizer.json",
        )
        self.providers = self.model.encoder_decoder.encoder.session.get_providers()

    def __call__(self, image: Image.Image) -> str:
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        text, _ = self.model(buf.getvalue())
        return str(text or "").strip()
