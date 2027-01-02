import * as ort from 'onnxruntime-web';
import { PSM } from 'tesseract.js';
import { getTesseractWorker } from './tesseract_ocr';
import type { OnnxAnnotationResult, OnnxPipelineResponse } from './yolo_face';

const DET_MODEL_URL = '/onnx-models/paddle_det.onnx';
const REC_MODEL_URL = '/onnx-models/paddle_rec_vi.onnx';
const DICT_URL = '/onnx-models/paddle_rec_dict.json';

let detSessionPromise: Promise<ort.InferenceSession> | null = null;
let recSessionPromise: Promise<ort.InferenceSession> | null = null;
let dictPromise: Promise<string[]> | null = null;

async function createSession(url: string): Promise<ort.InferenceSession> {
  ort.env.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/onnxruntime-web/dist/';
  try {
    return await ort.InferenceSession.create(url, { executionProviders: ['webgpu'] });
  } catch {
    return await ort.InferenceSession.create(url, { executionProviders: ['wasm'] });
  }
}

async function getOcrResources() {
  if (!detSessionPromise) detSessionPromise = createSession(DET_MODEL_URL);
  if (!recSessionPromise) recSessionPromise = createSession(REC_MODEL_URL);
  if (!dictPromise) {
    dictPromise = fetch(DICT_URL).then((r) => r.json() as Promise<string[]>);
  }
  const [det, rec, dict] = await Promise.all([detSessionPromise, recSessionPromise, dictPromise]);
  return { det, rec, dict };
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Failed to load image for ONNX OCR.'));
    img.src = src;
  });
}

function extractBoxesFromProbMap(
  probMap: Float32Array,
  mapW: number,
  mapH: number,
  origW: number,
  origH: number,
  thresh = 0.3,
): Array<[number, number, number, number]> {
  const visited = new Uint8Array(mapW * mapH);
  const boxes: Array<[number, number, number, number]> = [];
  const scaleX = origW / mapW;
  const scaleY = origH / mapH;
  const queue = new Int32Array(mapW * mapH);

  for (let y = 0; y < mapH; y++) {
    for (let x = 0; x < mapW; x++) {
      const startIdx = y * mapW + x;
      if (visited[startIdx] || probMap[startIdx] <= thresh) continue;

      let head = 0;
      let tail = 0;
      queue[tail++] = startIdx;
      visited[startIdx] = 1;

      let minX = x;
      let maxX = x;
      let minY = y;
      let maxY = y;
      let count = 0;

      while (head < tail) {
        const idx = queue[head++];
        const cx = idx % mapW;
        const cy = (idx / mapW) | 0;
        count++;
        if (cx < minX) minX = cx;
        if (cx > maxX) maxX = cx;
        if (cy < minY) minY = cy;
        if (cy > maxY) maxY = cy;

        const neighbors = [idx - 1, idx + 1, idx - mapW, idx + mapW];
        for (const nIdx of neighbors) {
          if (nIdx < 0 || nIdx >= mapW * mapH || visited[nIdx]) continue;
          const nx = nIdx % mapW;
          if (Math.abs(nx - cx) > 1) continue;
          if (probMap[nIdx] > thresh) {
            visited[nIdx] = 1;
            queue[tail++] = nIdx;
          }
        }
      }

      if (count < 12) continue;
      const bw = maxX - minX + 1;
      const bh = maxY - minY + 1;
      if (bw < 4 || bh < 4) continue;

      // DBNet unclip expansion: recover full text box (including diacritics) from shrunk kernel
      const area = bw * bh;
      const perimeter = 2 * (bw + bh);
      const unclipDist = (area * 1.6) / perimeter;
      const padY = Math.max(2, unclipDist);
      const padX = Math.max(2, unclipDist * 1.1);
      const ox = Math.max(0, (minX - padX) * scaleX);
      const oy = Math.max(0, (minY - padY) * scaleY);
      const ow = Math.min(origW - ox, (bw + padX * 2) * scaleX);
      const oh = Math.min(origH - oy, (bh + padY * 2) * scaleY);
      boxes.push([ox, oy, ow, oh]);
    }
  }

  return boxes.sort((a, b) => a[1] - b[1] || a[0] - b[0]);
}

function ctcDecode(logits: Float32Array, seqLen: number, vocabSize: number, dict: string[]): string {
  let out = '';
  let prevIdx = -1;
  for (let t = 0; t < seqLen; t++) {
    const offset = t * vocabSize;
    let bestIdx = 0;
    let bestVal = logits[offset];
    for (let c = 1; c < vocabSize; c++) {
      if (logits[offset + c] > bestVal) {
        bestVal = logits[offset + c];
        bestIdx = c;
      }
    }
    if (bestIdx !== 0 && bestIdx !== prevIdx) {
      const ch = dict[bestIdx];
      if (ch) out += ch;
    }
    prevIdx = bestIdx;
  }
  return out.trim();
}

export async function runOcrPipeline(imageSource: string | File): Promise<OnnxPipelineResponse> {
  const t0 = performance.now();
  const { det, rec, dict } = await getOcrResources();

  const src = typeof imageSource === 'string' ? imageSource : URL.createObjectURL(imageSource);
  try {
    const img = await loadImage(src);
    const origW = img.naturalWidth;
    const origH = img.naturalHeight;

    // Stage 1: PaddleOCR Detection (resize to multiple of 32, max side 960)
    const ratio = Math.min(1, 960 / Math.max(origW, origH));
    const detW = Math.max(32, Math.round((origW * ratio) / 32) * 32);
    const detH = Math.max(32, Math.round((origH * ratio) / 32) * 32);

    const detCanvas = document.createElement('canvas');
    detCanvas.width = detW;
    detCanvas.height = detH;
    const detCtx = detCanvas.getContext('2d');
    if (!detCtx) throw new Error('Could not get 2D canvas context.');

    detCtx.drawImage(img, 0, 0, detW, detH);
    const detPixels = detCtx.getImageData(0, 0, detW, detH).data;
    const detPlane = detW * detH;
    const detInput = new Float32Array(3 * detPlane);
    const mean = [0.485, 0.456, 0.406];
    const std = [0.229, 0.224, 0.225];
    for (let i = 0; i < detPlane; i++) {
      detInput[i] = (detPixels[i * 4] / 255 - mean[0]) / std[0];
      detInput[detPlane + i] = (detPixels[i * 4 + 1] / 255 - mean[1]) / std[1];
      detInput[2 * detPlane + i] = (detPixels[i * 4 + 2] / 255 - mean[2]) / std[2];
    }

    const detTensor = new ort.Tensor('float32', detInput, [1, 3, detH, detW]);
    const detOut = await det.run({ [det.inputNames[0]]: detTensor });
    const probMap = detOut[det.outputNames[0]].data as Float32Array;
    const boxes = extractBoxesFromProbMap(probMap, detW, detH, origW, origH);

    // Stage 2: PaddleOCR Recognition per detected box (height = 48)
    const annotations: OnnxAnnotationResult[] = [];
    const recCanvas = document.createElement('canvas');
    const recCtx = recCanvas.getContext('2d');
    if (!recCtx) throw new Error('Could not get 2D canvas context for recognition.');

    for (let idx = 0; idx < boxes.length; idx++) {
      const [bx, by, bw, bh] = boxes[idx];
      const recH = 48;
      const recW = Math.min(640, Math.max(48, Math.ceil(((bw / Math.max(1, bh)) * recH) / 4) * 4));
      recCanvas.width = recW;
      recCanvas.height = recH;
      recCtx.drawImage(img, bx, by, bw, bh, 0, 0, recW, recH);

      const recPixels = recCtx.getImageData(0, 0, recW, recH).data;
      const recPlane = recW * recH;
      const recInput = new Float32Array(3 * recPlane);
      for (let i = 0; i < recPlane; i++) {
        recInput[i] = (recPixels[i * 4] / 255 - 0.5) / 0.5;
        recInput[recPlane + i] = (recPixels[i * 4 + 1] / 255 - 0.5) / 0.5;
        recInput[2 * recPlane + i] = (recPixels[i * 4 + 2] / 255 - 0.5) / 0.5;
      }

      const recTensor = new ort.Tensor('float32', recInput, [1, 3, recH, recW]);
      const recOut = await rec.run({ [rec.inputNames[0]]: recTensor });
      const outTensor = recOut[rec.outputNames[0]];
      const logits = outTensor.data as Float32Array;
      const [, seqLen, vocabSize] = outTensor.dims;
      const text = ctcDecode(logits, seqLen, vocabSize, dict);
      if (!text) continue;

      annotations.push({
        id: `onnx-ocr-${idx + 1}`,
        label: 'text',
        transcription: text,
        confidence: 0.9,
        bbox: [bx, by, bw, bh],
        points: [
          [bx, by],
          [bx + bw, by + bh],
        ],
      });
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
  } finally {
    if (typeof imageSource !== 'string') {
      URL.revokeObjectURL(src);
    }
  }
}

export async function runPaddleDetTesseractOcr(imageSource: string | File): Promise<OnnxPipelineResponse> {
  const t0 = performance.now();
  if (!detSessionPromise) detSessionPromise = createSession(DET_MODEL_URL);
  const [det, worker] = await Promise.all([detSessionPromise, getTesseractWorker(PSM.SINGLE_LINE)]);

  const src = typeof imageSource === 'string' ? imageSource : URL.createObjectURL(imageSource);
  try {
    const img = await loadImage(src);
    const origW = img.naturalWidth;
    const origH = img.naturalHeight;

    const ratio = Math.min(1, 960 / Math.max(origW, origH));
    const detW = Math.max(32, Math.round((origW * ratio) / 32) * 32);
    const detH = Math.max(32, Math.round((origH * ratio) / 32) * 32);

    const detCanvas = document.createElement('canvas');
    detCanvas.width = detW;
    detCanvas.height = detH;
    const detCtx = detCanvas.getContext('2d');
    if (!detCtx) throw new Error('Could not get 2D canvas context.');

    detCtx.drawImage(img, 0, 0, detW, detH);
    const detPixels = detCtx.getImageData(0, 0, detW, detH).data;
    const detPlane = detW * detH;
    const detInput = new Float32Array(3 * detPlane);
    const mean = [0.485, 0.456, 0.406];
    const std = [0.229, 0.224, 0.225];
    for (let i = 0; i < detPlane; i++) {
      detInput[i] = (detPixels[i * 4] / 255 - mean[0]) / std[0];
      detInput[detPlane + i] = (detPixels[i * 4 + 1] / 255 - mean[1]) / std[1];
      detInput[2 * detPlane + i] = (detPixels[i * 4 + 2] / 255 - mean[2]) / std[2];
    }

    const detTensor = new ort.Tensor('float32', detInput, [1, 3, detH, detW]);
    const detOut = await det.run({ [det.inputNames[0]]: detTensor });
    const probMap = detOut[det.outputNames[0]].data as Float32Array;
    const boxes = extractBoxesFromProbMap(probMap, detW, detH, origW, origH);

    const annotations: OnnxAnnotationResult[] = [];
    const cropCanvas = document.createElement('canvas');
    const cropCtx = cropCanvas.getContext('2d');
    if (!cropCtx) throw new Error('Could not get 2D canvas context for crop.');

    for (let idx = 0; idx < boxes.length; idx++) {
      const [bx, by, bw, bh] = boxes[idx];
      const scale = Math.max(1, Math.min(3, 64 / Math.max(1, bh)));
      const pad = 12;
      const drawW = Math.max(1, Math.round(bw * scale));
      const drawH = Math.max(1, Math.round(bh * scale));

      cropCanvas.width = drawW + pad * 2;
      cropCanvas.height = drawH + pad * 2;
      cropCtx.fillStyle = '#ffffff';
      cropCtx.fillRect(0, 0, cropCanvas.width, cropCanvas.height);
      cropCtx.imageSmoothingEnabled = true;
      cropCtx.imageSmoothingQuality = 'high';
      cropCtx.drawImage(img, bx, by, bw, bh, pad, pad, drawW, drawH);

      // Normalize to dark-text-on-light-background with contrast boost for Tesseract
      const imgData = cropCtx.getImageData(0, 0, cropCanvas.width, cropCanvas.height);
      const px = imgData.data;
      let lumSum = 0;
      let count = 0;
      for (let y = pad; y < pad + drawH; y++) {
        for (let x = pad; x < pad + drawW; x++) {
          const i = (y * cropCanvas.width + x) * 4;
          lumSum += 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
          count++;
        }
      }
      const invert = count > 0 && lumSum / count < 128;
      for (let i = 0; i < px.length; i += 4) {
        let gray = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
        if (invert) gray = 255 - gray;
        // Gentle contrast stretch around midpoint
        gray = Math.max(0, Math.min(255, (gray - 128) * 1.35 + 128));
        px[i] = gray;
        px[i + 1] = gray;
        px[i + 2] = gray;
      }
      cropCtx.putImageData(imgData, 0, 0);

      const { data } = await worker.recognize(cropCanvas);
      const text = data.text.trim();
      if (!text) continue;

      annotations.push({
        id: `hybrid-ocr-${idx + 1}`,
        label: 'text',
        transcription: text,
        confidence: Number(((data.confidence ?? 0) / 100).toFixed(4)),
        bbox: [bx, by, bw, bh],
        points: [
          [bx, by],
          [bx + bw, by + bh],
        ],
      });
    }

    return {
      function_id: 'browser:paddle-tesseract',
      image_file_name: typeof imageSource === 'string' ? imageSource : imageSource.name,
      annotations,
      metrics: {
        inference_ms: Math.round(performance.now() - t0),
        ram_mb: 0,
        vram_mb: 0,
      },
    };
  } finally {
    if (typeof imageSource !== 'string') {
      URL.revokeObjectURL(src);
    }
  }
}
