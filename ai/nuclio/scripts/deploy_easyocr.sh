#!/usr/bin/env bash
# Deploy EasyOCR Nuclio function from this repo.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
FUNC_DIR="$ROOT/ai/nuclio/functions/easyocr"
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

if [[ ! -f "$FUNC_DIR/models/craft_mlt_25k.onnx" || ! -f "$FUNC_DIR/models/latin_g2.onnx" ]]; then
  echo "Thiếu model ONNX trong $FUNC_DIR/models."
  exit 1
fi

nuctl create project "$PROJECT" --platform "$PLATFORM" 2>/dev/null || true
echo "==> Deploy easyocr từ $FUNC_DIR ($FUNC_FILE)"
nuctl deploy easyocr \
  --project-name "$PROJECT" \
  --path "$FUNC_DIR" \
  --platform "$PLATFORM" \
  --file "$FUNC_FILE"
docker update --restart unless-stopped nuclio-nuclio-easyocr >/dev/null 2>&1 || true
