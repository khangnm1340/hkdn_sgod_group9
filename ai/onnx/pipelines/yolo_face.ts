import * as ort from 'onnxruntime-web';

export interface OnnxAnnotationResult {
  id: string;
  label: string;
  transcription?: string;
  confidence: number;
  bbox: [number, number, number, number];
  points: [number, number][];
}

export interface OnnxPipelineResponse {
  function_id: string;
  image_file_name: string;
  annotations: OnnxAnnotationResult[];
  metrics: {
    inference_ms: number;
    ram_mb: number;
    vram_mb: number;
  };
}

const MODEL_URL = '/onnx-models/yolov8n-face.onnx';
const INPUT_SIZE = 640;

let sessionPromise: Promise<{ session: ort.InferenceSession; provider: 'webgpu' | 'wasm' }> | null = null;

async function getSession() {
  if (!sessionPromise) {
    sessionPromise = (async () => {
      ort.env.wasm.wasmPaths = 'https://cdn.jsdelivr.net/npm/onnxruntime-web/dist/';
      try {
        const session = await ort.InferenceSession.create(MODEL_URL, {
          executionProviders: ['webgpu'],
        });
        return { session, provider: 'webgpu' as const };
      } catch {
        const session = await ort.InferenceSession.create(MODEL_URL, {
          executionProviders: ['wasm'],
        });
        return { session, provider: 'wasm' as const };
      }
    })();
  }
  return sessionPromise;
}

function loadImage(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Failed to load image for ONNX inference.'));
    img.src = src;
  });
}

function iou(a: [number, number, number, number], b: [number, number, number, number]): number {
  const x1 = Math.max(a[0], b[0]);
  const y1 = Math.max(a[1], b[1]);
  const x2 = Math.min(a[0] + a[2], b[0] + b[2]);
  const y2 = Math.min(a[1] + a[3], b[1] + b[3]);
  const inter = Math.max(0, x2 - x1) * Math.max(0, y2 - y1);
  const union = a[2] * a[3] + b[2] * b[3] - inter;
  return union > 0 ? inter / union : 0;
}

function nms(
  boxes: Array<{ bbox: [number, number, number, number]; score: number }>,
  iouThreshold = 0.45,
) {
  const sorted = [...boxes].sort((a, b) => b.score - a.score);
  const kept: typeof boxes = [];
  for (const item of sorted) {
    if (kept.every((k) => iou(k.bbox, item.bbox) < iouThreshold)) {
      kept.push(item);
    }
  }
  return kept;
}

export async function runYoloFaceOnnx(
  imageSource: string | File,
  confThreshold = 0.35,
): Promise<OnnxPipelineResponse> {
  const t0 = performance.now();
  const { session } = await getSession();

  const src = typeof imageSource === 'string' ? imageSource : URL.createObjectURL(imageSource);
  try {
    const img = await loadImage(src);
    const origW = img.naturalWidth;
    const origH = img.naturalHeight;

    const canvas = document.createElement('canvas');
    canvas.width = INPUT_SIZE;
    canvas.height = INPUT_SIZE;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Could not get 2D canvas context.');

    ctx.drawImage(img, 0, 0, INPUT_SIZE, INPUT_SIZE);
    const { data } = ctx.getImageData(0, 0, INPUT_SIZE, INPUT_SIZE);

    const floatData = new Float32Array(3 * INPUT_SIZE * INPUT_SIZE);
    const planeSize = INPUT_SIZE * INPUT_SIZE;
    for (let i = 0; i < planeSize; i++) {
      floatData[i] = data[i * 4] / 255;
      floatData[planeSize + i] = data[i * 4 + 1] / 255;
      floatData[2 * planeSize + i] = data[i * 4 + 2] / 255;
    }

    const inputName = session.inputNames[0];
    const tensor = new ort.Tensor('float32', floatData, [1, 3, INPUT_SIZE, INPUT_SIZE]);
    const results = await session.run({ [inputName]: tensor });
    const output = results[session.outputNames[0]];
    const outData = output.data as Float32Array;
    const [, channels, numBoxes] = output.dims;

    const rawBoxes: Array<{ bbox: [number, number, number, number]; score: number }> = [];
    const scaleX = origW / INPUT_SIZE;
    const scaleY = origH / INPUT_SIZE;

    for (let i = 0; i < numBoxes; i++) {
      let bestScore = 0;
      for (let c = 4; c < channels; c++) {
        const s = outData[c * numBoxes + i];
        if (s > bestScore) bestScore = s;
      }
      if (bestScore < confThreshold) continue;

      const cx = outData[0 * numBoxes + i] * scaleX;
      const cy = outData[1 * numBoxes + i] * scaleY;
      const w = outData[2 * numBoxes + i] * scaleX;
      const h = outData[3 * numBoxes + i] * scaleY;
      const x = Math.max(0, cx - w / 2);
      const y = Math.max(0, cy - h / 2);

      rawBoxes.push({ bbox: [x, y, w, h], score: bestScore });
    }

    const kept = nms(rawBoxes);
    const annotations: OnnxAnnotationResult[] = kept.map((item, idx) => {
      const [x, y, w, h] = item.bbox;
      return {
        id: `onnx-face-${idx + 1}`,
        label: 'face',
        confidence: Number(item.score.toFixed(4)),
        bbox: [x, y, w, h],
        points: [
          [x, y],
          [x + w, y + h],
        ],
      };
    });

    return {
      function_id: 'onnx:yolov8n-face',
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
