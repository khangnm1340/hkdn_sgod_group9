import axios from 'axios';
import {
  getImageAnnotationsApi,
  replaceImageAnnotationsApi,
  type SaveAnnotationInput,
} from './annotations';
import { apiClient } from '../lib/api-client';
import { getJobImageByOrdinalApi } from './jobs';

/** Proxy Vite `/ai` → ai-service :8100 (vite.config.ts). */
export const aiClient = axios.create({
  baseURL: '/ai',
  timeout: 300_000,
});

/** Khớp ai-service AnnotationOut / backend OCR write. */
export interface AiAnnotation {
  id: string;
  image_file_name: string;
  kind: 'ocr';
  shape_type: 'rectangle';
  points: number[][];
  bbox: [number, number, number, number];
  text_value: string | null;
  transcription: string | null;
  confidence: number | null;
}

export interface DetectOcrResponse {
  image_file_name: string;
  count: number;
  annotations: AiAnnotation[];
}

export interface AutoLabelJobResult {
  imagesProcessed: number;
  boxesAdded: number;
  errors: string[];
}

export async function detectOcrApi(
  blob: Blob,
  imageFileName: string,
  minConfidence = 0.3,
): Promise<DetectOcrResponse> {
  const form = new FormData();
  form.append('file', blob, imageFileName);
  form.append('image_file_name', imageFileName);
  form.append('min_confidence', String(minConfidence));
  const { data } = await aiClient.post<DetectOcrResponse>('/api/v1/detect/ocr', form);
  return data;
}

function toSaveInput(a: AiAnnotation): SaveAnnotationInput {
  return {
    kind: 'ocr',
    shape_type: 'rectangle',
    bbox: a.bbox,
    text_value: a.text_value ?? a.transcription ?? '',
  };
}

/**
 * EasyOCR trên mọi ảnh của job (ordinal 0-based).
 * Chỉ merge/ghi annotation kind=ocr; không đụng face.
 */
export async function autoLabelJobApi(
  jobId: string,
  imageCount: number,
  onProgress?: (done: number, total: number) => void,
): Promise<AutoLabelJobResult> {
  const total = Math.max(0, imageCount);
  let boxesAdded = 0;
  const errors: string[] = [];

  for (let ordinal = 0; ordinal < total; ordinal += 1) {
    const label = ordinal + 1;
    try {
      const page = await getJobImageByOrdinalApi(jobId, ordinal);
      const imageId = page.image.id;
      const filename = page.image.filename || `image-${label}.jpg`;

      const fileResp = await apiClient.get<Blob>(`/v1/images/${imageId}/file/`, {
        responseType: 'blob',
      });
      const detected = await detectOcrApi(fileResp.data, filename);
      const ocrBoxes = detected.annotations.map(toSaveInput);

      const current = await getImageAnnotationsApi(imageId);
      // Giữ nhãn không phải OCR (nếu có); OCR cũ + OCR mới từ AI
      const keptOther: SaveAnnotationInput[] = current.annotations
        .filter((a) => a.kind !== 'ocr')
        .map((a) => ({
          kind: a.kind,
          shape_type: 'rectangle' as const,
          bbox: a.bbox,
          text_value: a.text_value ?? a.transcription,
        }));

      await replaceImageAnnotationsApi(imageId, [...keptOther, ...ocrBoxes]);
      boxesAdded += ocrBoxes.length;
    } catch (err) {
      const msg = axios.isAxiosError(err)
        ? !err.response
          ? `Image #${label}: cannot reach AI service (is :8100 running?)`
          : `Image #${label}: ${err.response.status} ${err.message}`
        : `Image #${label}: failed`;
      errors.push(msg);
    }
    onProgress?.(label, total);
  }

  return { imagesProcessed: total, boxesAdded, errors };
}
