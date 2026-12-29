#!/usr/bin/env bash
# Deploy LaTeX-OCR Nuclio function from this repo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
FUNC_DIR="$ROOT/ai/nuclio/functions/latex-ocr"
FUNC_NAME="latex-ocr"
PROJECT="${NUCLIO_PROJECT:-annotation-ai}"
PLATFORM="${NUCTL_PLATFORM:-local}"

export NUCTL_PLATFORM="$PLATFORM"

if ! command -v nuctl >/dev/null 2>&1; then
  if [[ -x "$HOME/.local/bin/nuctl" ]]; then
    export PATH="$HOME/.local/bin:$PATH"
  else
    echo "Thiếu nuctl."
    exit 1
  fi
fi

FUNC_FILE="$FUNC_DIR/function.yaml"
if [[ "${GPU:-0}" == "1" ]]; then
  if ! command -v nvidia-smi >/dev/null 2>&1 || ! nvidia-smi >/dev/null 2>&1; then
    echo "GPU=1 nhưng nvidia-smi chưa chạy."
    exit 1
  fi
  FUNC_FILE="$FUNC_DIR/function-gpu.yaml"
fi

if [[ ! -f "$FUNC_DIR/models/encoder.onnx" || ! -f "$FUNC_DIR/models/decoder.onnx" || ! -f "$FUNC_DIR/models/image_resizer.onnx" || ! -f "$FUNC_DIR/models/tokenizer.json" ]]; then
  echo "Thiếu model ONNX trong $FUNC_DIR/models."
  exit 1
fi
if [[ ! -d "$FUNC_DIR/rapid_latex_ocr" ]]; then
  echo "Thiếu $FUNC_DIR/rapid_latex_ocr."
  exit 1
fi

nuctl create project "$PROJECT" --platform "$PLATFORM" 2>/dev/null || true
echo "==> Deploy $FUNC_NAME từ $FUNC_DIR ($FUNC_FILE)"
nuctl deploy "$FUNC_NAME" \
  --project-name "$PROJECT" \
  --path "$FUNC_DIR" \
  --platform "$PLATFORM" \
  --file "$FUNC_FILE"
docker update --restart unless-stopped nuclio-nuclio-latex-ocr >/dev/null 2>&1 || true
