import { createWorker, PSM, type Worker } from 'tesseract.js';
import type { OnnxAnnotationResult, OnnxPipelineResponse } from './yolo_face';

let tesseractWorkerPromise: Promise<Worker> | null = null;

export async function getTesseractWorker(psm: PSM = PSM.SPARSE_TEXT): Promise<Worker> {
  if (!tesseractWorkerPromise) {
    tesseractWorkerPromise = (async () => {
      const worker = await createWorker('vie+eng');
      return worker;
    })();
  }
  const worker = await tesseractWorkerPromise;
  await worker.setParameters({ tessedit_pageseg_mode: psm });
  return worker;
}

export async function runTesseractOcr(imageSource: string | File): Promise<OnnxPipelineResponse> {
  const t0 = performance.now();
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
          id: `tesseract-ocr-${idx}`,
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
    function_id: 'browser:tesseract',
    image_file_name: typeof imageSource === 'string' ? imageSource : imageSource.name,
    annotations,
    metrics: {
      inference_ms: Math.round(performance.now() - t0),
      ram_mb: 0,
      vram_mb: 0,
    },
  };
}
