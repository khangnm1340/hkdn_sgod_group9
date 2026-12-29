#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[1/2] Starting nuclio-dashboard..."
docker compose -f docker-compose.nuclio.yml up -d

echo "[2/2] Ensuring default project and deploying functions..."
nuctl get project default --platform local >/dev/null 2>&1 || nuctl create project default --platform local
nuctl deploy paddleocr-vietocr \
  --path "$SCRIPT_DIR/functions/paddleocr-vietocr" \
  --project-name default \
  --platform local

nuctl deploy yolov8n-face \
  --path "$SCRIPT_DIR/functions/yolov8n-face" \
  --project-name default \
  --platform local

echo "Done. Check status with: nuctl get function --platform local"

nuctl deploy mineru-latex \
  --path "$SCRIPT_DIR/functions/mineru-latex" \
  --project-name default \
  --platform local
