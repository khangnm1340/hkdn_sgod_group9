#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if ! command -v nuctl >/dev/null 2>&1 && [[ -x "$HOME/.local/bin/nuctl" ]]; then
  export PATH="$HOME/.local/bin:$PATH"
fi

GPU_FLAG=0
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  GPU_FLAG=1
fi

echo "[1/4] Starting nuclio-dashboard..."
docker compose -f docker-compose.nuclio.yml up -d

echo "[2/4] Deploying project models..."
nuctl get project default --platform local >/dev/null 2>&1 || nuctl create project default --platform local

PADDLE_FILE="$SCRIPT_DIR/functions/paddleocr-vietocr/function.yaml"
YOLO_FILE="$SCRIPT_DIR/functions/yolov8n-face/function.yaml"
if [[ "$GPU_FLAG" == "1" ]]; then
  PADDLE_FILE="$SCRIPT_DIR/functions/paddleocr-vietocr/function-gpu.yaml"
  YOLO_FILE="$SCRIPT_DIR/functions/yolov8n-face/function-gpu.yaml"
fi

nuctl deploy paddleocr-vietocr \
  --path "$SCRIPT_DIR/functions/paddleocr-vietocr" \
  --file "$PADDLE_FILE" \
  --project-name default \
  --platform local

nuctl deploy yolov8n-face \
  --path "$SCRIPT_DIR/functions/yolov8n-face" \
  --file "$YOLO_FILE" \
  --project-name default \
  --platform local

echo "[3/4] Deploying EasyOCR and LaTeX-OCR..."
GPU="$GPU_FLAG" bash "$SCRIPT_DIR/scripts/deploy_easyocr.sh"
GPU="$GPU_FLAG" bash "$SCRIPT_DIR/scripts/deploy_latex_ocr.sh"

echo "[4/4] Deploying MinerU LaTeX..."
nuctl deploy mineru-latex \
  --path "$SCRIPT_DIR/functions/mineru-latex" \
  --project-name default \
  --platform local

echo "Done. Check status with: nuctl get function --platform local"
