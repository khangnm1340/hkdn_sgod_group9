import { apiClient } from '../lib/api-client';
import type { BackendUserBrief } from './tasks';

export type BackendJobStatus = 'in_progress' | 'completed';
export type BackendJobStage = 'worker' | 'supervisor' | 'reviewer';

export interface BackendJob {
  id: string;
  seq: number;
  dataset: {
    id: string;
    name: string;
  };
  assignee: BackendUserBrief;
  worker: BackendUserBrief;
  created_by: BackendUserBrief | null;
  stage: BackendJobStage;
  status: BackendJobStatus;
  quantity: number;
  image_count: number;
  created_at: string;
  updated_at: string;
  can_manage: boolean;
  can_edit: boolean;
}

export interface BackendJobImage {
  id: string;
  original_filename: string;
  width: number;
  height: number;
  size_bytes: number;
  ocr_count: number;
  face_count: number;
  job_id: string | null;
  can_edit: boolean;
  can_delete: boolean;
}

export interface JobImagesResponse {
  job: BackendJob;
  results: BackendJobImage[];
}

export async function listUsersApi(search?: string): Promise<BackendUserBrief[]> {
  const { data } = await apiClient.get<BackendUserBrief[]>('/v1/users/', {
    params: search?.trim() ? { search: search.trim() } : undefined,
  });
  return data;
}

export async function listJobsApi(datasetId?: string): Promise<BackendJob[]> {
  const { data } = await apiClient.get<BackendJob[]>('/v1/jobs/', {
    params: datasetId ? { dataset: datasetId } : undefined,
  });
  return data;
}

export async function getJobApi(jobId: string): Promise<BackendJob> {
  const { data } = await apiClient.get<BackendJob>(`/v1/jobs/${jobId}/`);
  return data;
}

export async function createJobApi(payload: {
  dataset: string;
  assignee: number;
  quantity: number;
  stage?: BackendJobStage;
}): Promise<BackendJob> {
  const { data } = await apiClient.post<BackendJob>('/v1/jobs/', payload);
  return data;
}

export async function updateJobApi(
  jobId: string,
  payload: { status?: BackendJobStatus; assignee?: number; stage?: BackendJobStage },
): Promise<BackendJob> {
  const { data } = await apiClient.patch<BackendJob>(`/v1/jobs/${jobId}/`, payload);
  return data;
}

export async function listJobImagesApi(jobId: string): Promise<JobImagesResponse> {
  const { data } = await apiClient.get<JobImagesResponse>(`/v1/jobs/${jobId}/images/`);
  return data;
}

export async function importJobAnnotationsApi(
  jobId: string,
  file: File,
  mode: 'merge' | 'replace' = 'merge',
): Promise<Record<string, unknown>> {
  const form = new FormData();
  form.append('file', file);
  form.append('mode', mode);
  const { data } = await apiClient.post<Record<string, unknown>>(
    `/v1/jobs/${jobId}/annotations/import/`,
    form,
  );
  return data;
}

export async function exportJobAnnotationsApi(
  jobId: string,
  seq: number,
  includeImages = false,
): Promise<void> {
  const response = await apiClient.get<Blob>(`/v1/jobs/${jobId}/export/`, {
    params: { include_images: includeImages },
    responseType: 'blob',
  });
  const url = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = url;
  link.download = includeImages ? `job-${seq}-export.zip` : `job-${seq}-annotations.json`;
  link.click();
  URL.revokeObjectURL(url);
}
