import { runOcrPipeline, runPaddleDetTesseractOcr } from './ocr_pipeline';
import { runTesseractOcr } from './tesseract_ocr';
import { runYoloFaceOnnx, type OnnxPipelineResponse } from './yolo_face';

export { runYoloFaceOnnx, type OnnxAnnotationResult, type OnnxPipelineResponse } from './yolo_face';
export { runOcrPipeline, runPaddleDetTesseractOcr } from './ocr_pipeline';
export { runTesseractOcr } from './tesseract_ocr';

export interface BrowserAiModel {
  id: string;
  name: string;
  kind: 'face' | 'ocr';
  framework: string;
  description: string;
}

export const BROWSER_AI_MODELS: BrowserAiModel[] = [
  {
    id: 'browser:yolo-face',
    name: 'YOLOv8n-face (Browser WebGPU/WASM)',
    kind: 'face',
    framework: 'onnxruntime-web',
    description: 'Face detection running locally in the browser via ONNX Runtime Web.',
  },
  {
    id: 'browser:ocr-pipeline',
    name: 'OCR Pipeline (ONNX: PaddleOCR)',
    kind: 'ocr',
    framework: 'onnxruntime-web',
    description: '2-stage ONNX OCR pipeline (PaddleOCR detection + recognition).',
  },
  {
    id: 'browser:paddle-tesseract',
    name: 'OCR Hybrid (PaddleDet ONNX + Tesseract)',
    kind: 'ocr',
    framework: 'onnx + tesseract.js',
    description: 'PaddleOCR ONNX text detection paired with Tesseract WASM recognition.',
  },
  {
    id: 'browser:ocr-wasm',
    name: 'OCR vie+eng (Browser WASM)',
    kind: 'ocr',
    framework: 'tesseract.js',
    description: 'Tesseract.js WASM OCR for Vietnamese and English.',
  },
];

export async function runBrowserAiModel(
  modelId: string,
  imageSource: string | File,
): Promise<OnnxPipelineResponse> {
  switch (modelId) {
    case 'browser:yolo-face':
      return runYoloFaceOnnx(imageSource);
    case 'browser:ocr-pipeline':
      return runOcrPipeline(imageSource);
    case 'browser:paddle-tesseract':
      return runPaddleDetTesseractOcr(imageSource);
    case 'browser:ocr-wasm':
      return runTesseractOcr(imageSource);
    default:
      throw new Error(`Unknown Browser AI model: ${modelId}`);
  }
}
