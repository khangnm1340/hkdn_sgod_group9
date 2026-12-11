import { apiClient } from '../lib/api-client';
import type { EditorMode } from '../lib/editor-utils';
import type { BackendJobImage } from './jobs';

export interface BackendAnnotation {
  id: string;
  image_id: string;
  kind: EditorMode;
  shape_type: 'rectangle' | 'polygon';
  points: number[][];
  bbox: [number, number, number, number];
  text_value: string | null;
  transcription: string | null;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface ImageAnnotationsResponse {
  image: BackendJobImage;
  annotations: BackendAnnotation[];
}

export interface SaveAnnotationInput {
  kind: EditorMode;
  shape_type: 'rectangle';
  bbox: [number, number, number, number];
  text_value?: string | null;
}

export function getImageFileUrl(imageId: string): string {
  return `/api/v1/images/${imageId}/file/`;
}

export async function getImageAnnotationsApi(
  imageId: string,
): Promise<ImageAnnotationsResponse> {
  const { data } = await apiClient.get<ImageAnnotationsResponse>(
    `/v1/images/${imageId}/annotations/`,
  );
  return data;
}

export async function replaceImageAnnotationsApi(
  imageId: string,
  annotations: SaveAnnotationInput[],
): Promise<ImageAnnotationsResponse> {
  const { data } = await apiClient.put<ImageAnnotationsResponse>(
    `/v1/images/${imageId}/annotations/`,
    { annotations },
  );
  return data;
}
