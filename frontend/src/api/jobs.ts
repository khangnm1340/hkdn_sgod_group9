import { apiClient } from '../lib/api-client';
import type { BackendAnnotation } from './annotations';
import type { BackendUserBrief } from './tasks';

export type BackendJobStatus = 'in_progress' | 'completed';
export type BackendJobStage = 'annotation' | 'validation' | 'acceptance';

export interface BackendJob {
  id: string;
  seq: number;
  task_id: string;
  task: {
    id: string;
    name: string;
  };
  created_by: BackendUserBrief | null;
  status: BackendJobStatus;
  quantity: number;
  image_count: number;
  last_image_id: string | null;
  resume_ordinal: number | null;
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

export interface BackendOrdinalImage {
  id: string;
  filename: string;
  width: number;
  height: number;
  ordinal: number;
  size: number;
  checksum: string;
  file_url: string;
}

export interface JobImageByOrdinalResponse {
  task_id: string;
  job_id: string;
  ordinal: number;
  total_images: number;
  previous_ordinal: number | null;
  next_ordinal: number | null;
  image: BackendOrdinalImage;
  annotations: BackendAnnotation[];
}

const JOB_STAGES_STORAGE_KEY = 'label_space_job_stages';

// shortcut: backend Job model on main has no stage column yet; persist chosen stage in localStorage
export function getStoredJobStage(jobId: string): BackendJobStage {
  try {
    const raw = window.localStorage.getItem(JOB_STAGES_STORAGE_KEY);
    if (raw) {
      const map = JSON.parse(raw) as Record<string, BackendJobStage>;
      const value = map[jobId];
      if (value === 'annotation' || value === 'validation' || value === 'acceptance') {
        return value;
      }
    }
  } catch {
    // ignore storage errors
  }
  return 'annotation';
}

export function setStoredJobStage(jobId: string, stage: BackendJobStage): void {
  try {
    const raw = window.localStorage.getItem(JOB_STAGES_STORAGE_KEY);
    const map: Record<string, BackendJobStage> = raw
      ? (JSON.parse(raw) as Record<string, BackendJobStage>)
      : {};
    map[jobId] = stage;
    window.localStorage.setItem(JOB_STAGES_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export async function listJobsApi(taskId?: string): Promise<BackendJob[]> {
  const { data } = await apiClient.get<BackendJob[]>('/v1/jobs/', {
    params: taskId ? { task_id: taskId } : undefined,
  });
  return data;
}

export async function getJobApi(jobId: string): Promise<BackendJob> {
  const { data } = await apiClient.get<BackendJob>(`/v1/jobs/${jobId}/`);
  return data;
}

export async function createJobApi(payload: {
  task_id: string;
  quantity: number;
}): Promise<BackendJob> {
  const { data } = await apiClient.post<BackendJob>('/v1/jobs/', payload);
  return data;
}

export async function updateJobApi(
  jobId: string,
  payload: { status?: BackendJobStatus; last_image_id?: string },
): Promise<BackendJob> {
  const { data } = await apiClient.patch<BackendJob>(`/v1/jobs/${jobId}/`, payload);
  return data;
}

export async function getJobImageByOrdinalApi(
  jobId: string,
  ordinal: number,
): Promise<JobImageByOrdinalResponse> {
  const { data } = await apiClient.get<JobImageByOrdinalResponse>(
    `/v1/jobs/${jobId}/images/${ordinal}/`,
  );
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

export interface JobFaceDetectResponse {
  job_id: string;
  status: string;
  total_images: number;
  processed_images: number;
  skipped_images: number;
  faces_detected: number;
  mode: 'merge' | 'replace';
}

export async function autoDetectJobFacesApi(
  jobId: string,
  options: { threshold?: number; mode?: 'merge' | 'replace' } = {},
): Promise<JobFaceDetectResponse> {
  const { data } = await apiClient.post<JobFaceDetectResponse>(
    `/v1/jobs/${jobId}/face-detect/`,
    {
      threshold: options.threshold ?? 0.5,
      mode: options.mode ?? 'replace',
    },
  );
  return data;
}
