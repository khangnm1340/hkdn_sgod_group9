# ONNX Browser AI Pipelines

All client-side ONNX models and inference pipelines live here (separate from `frontend/`):

```text
onnx/
├── models/
│   └── yolov8n-face.onnx      # Exported YOLOv8n-face (11.7 MB)
├── pipelines/
│   ├── index.ts               # Public exports (@onnx/pipelines)
│   ├── yolo_face.ts           # YOLOv8n-face ONNX (WebGPU / WASM)
│   └── ocr_pipeline.ts        # 2-stage OCR pipeline (PaddleOCR det + VietOCR rec)
└── scripts/
    └── (export scripts)
```

`frontend/vite.config.ts` aliases `@onnx` -> `../onnx` and serves `../onnx/models` at `/onnx-models`.
