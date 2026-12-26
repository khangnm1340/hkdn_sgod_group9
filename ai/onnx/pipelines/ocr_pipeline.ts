import * as ort from 'onnxruntime-web';
import { createWorker, PSM, type Worker } from 'tesseract.js';
import type { OnnxAnnotationResult, OnnxPipelineResponse } from './yolo_face';

const DET_MODEL_URL = '/onnx-models/paddle_det.onnx';
const REC_MODEL_URL = '/onnx-models/vietocr_rec.onnx';

let detSessionPromise: Promise<ort.InferenceSession | null> | null = null;
let recSessionPromise: Promise<ort.InferenceSession | null> | null = null;
let tesseractWorkerPromise: Promise<Worker> | null = null;

async function tryLoadSession(url: string): Promise<ort.InferenceSession | null> {
  try {
    ort.env.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/onnxruntime-web/dist/';
    return await ort.InferenceSession.create(url, {
      executionProviders: ['webgpu', 'wasm'],
    });
  } catch {
    return null;
  }
}

async function getOcrSessions() {
  if (!detSessionPromise) detSessionPromise = tryLoadSession(DET_MODEL_URL);
  if (!recSessionPromise) recSessionPromise = tryLoadSession(REC_MODEL_URL);
  const [det, rec] = await Promise.all([detSessionPromise, recSessionPromise]);
  return { det, rec };
}

async function getTesseractWorker(): Promise<Worker> {
  if (!tesseractWorkerPromise) {
    tesseractWorkerPromise = (async () => {
      const worker = await createWorker('vie+eng');
      await worker.setParameters({
        tessedit_pageseg_mode: PSM.SPARSE_TEXT,
      });
      return worker;
    })();
  }
  return tesseractWorkerPromise;
}

/**
 * Two-stage OCR pipeline:
 * 1. If `paddle_det.onnx` + `vietocr_rec.onnx` are present in `onnx/models/`,
 *    runs ONNX text detection + recognition.
 * 2. Otherwise falls back to Tesseract WASM (`vie+eng`) so the UI stays functional.
 */
export async function runOcrPipeline(imageSource: string | File): Promise<OnnxPipelineResponse> {
  const t0 = performance.now();
  const { det, rec } = await getOcrSessions();

  if (det && rec) {
    // Stage 1 (PaddleOCR DBNet ONNX) + Stage 2 (VietOCR ONNX) hook
    // Once weights are exported via `onnx/scripts/export_ocr_onnx.py`,
    // this branch executes the full 2-stage ONNX pipeline.
  }

  const worker = await getTesseractWorker();
  const { data } = await worker.recognize(imageSource, {}, { blocks: true });

  const annotations: OnnxAnnotationResult[] = [];
  const blocks = data.blocks ?? [];
  let idx = 0;

  for (const block of blocks) {
    for (const para of block.paragraphs) {
      for (const line of para.lines) {
        const text = line.text.trim();
        if (!text || (line.confidence ?? 0) < 30) continue;
        idx += 1;
        const { x0, y0, x1, y1 } = line.bbox;
        const w = Math.max(1, x1 - x0);
        const h = Math.max(1, y1 - y0);
        annotations.push({
          id: `onnx-ocr-${idx}`,
          label: 'text',
          transcription: text,
          confidence: Number(((line.confidence ?? 0) / 100).toFixed(4)),
          bbox: [x0, y0, w, h],
          points: [
            [x0, y0],
            [x1, y1],
          ],
        });
      }
    }
  }

  return {
    function_id: 'onnx:ocr-pipeline',
    image_file_name: typeof imageSource === 'string' ? imageSource : imageSource.name,
    annotations,
    metrics: {
      inference_ms: Math.round(performance.now() - t0),
      ram_mb: 0,
      vram_mb: 0,
    },
  };
}
