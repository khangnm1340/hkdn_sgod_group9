import { apiClient } from '../lib/api-client';
import type { BackendAnnotation } from './annotations';
import type { BackendUserBrief } from './tasks';

export type BackendJobStatus = 'in_progress' | 'rejected' | 'completed';
export type BackendJobStage = 'annotation' | 'validation' | 'acceptance';
export type BackendJobState = 'new' | 'in_progress' | 'rejected' | 'completed';
export type BackendWorkflowAction =
  | 'start'
  | 'submit'
  | 'to_validation'
  | 'return_to_annotation'
  | 'to_acceptance'
  | 'accept';
export type BackendQCStatus = 'pending' | 'accepted' | 'rejected' | 'resubmitted';
export type JobType = 'ground_truth';
export type FrameSelectionMethod = 'random' | 'random_per_job' | 'manual';

export interface BackendJobQCProgress {
  pending: number;
  accepted: number;
  rejected: number;
  resubmitted: number;
}

export interface BackendQCImage {
  id: string;
  original_filename: string;
  order: number;
  qc_status: BackendQCStatus;
}

export interface BackendQCEvent {
  id: string;
  job_id: string;
  image_id: string;
  status: BackendQCStatus;
  comment: string;
  annotation_id: string | null;
  actor_id: number | null;
  created_at: string;
}

export interface JobCreationMeta {
  jobType: JobType;
  frameSelectionMethod: FrameSelectionMethod;
  frameCount: number;
  seed?: string;
}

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
  organization_id?: string | null;
  assignee_id?: number | null;
  assignee?: BackendUserBrief | null;
  stage?: BackendJobStage;
  state?: BackendJobState;
  qc_progress?: BackendJobQCProgress;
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

const JOB_ASSIGNEES_STORAGE_KEY = 'label_space_job_assignees';
const JOB_META_STORAGE_KEY = 'label_space_job_meta';

// shortcut: backend Job model on main has no assignee column yet; persist edited assignee in localStorage
export function getStoredJobAssignee(jobId: string, fallback = ''): string {
  try {
    const raw = window.localStorage.getItem(JOB_ASSIGNEES_STORAGE_KEY);
    if (raw) {
      const map = JSON.parse(raw) as Record<string, string>;
      if (typeof map[jobId] === 'string') return map[jobId];
    }
  } catch {
    // ignore storage errors
  }
  return fallback;
}

export function setStoredJobAssignee(jobId: string, assignee: string): void {
  try {
    const raw = window.localStorage.getItem(JOB_ASSIGNEES_STORAGE_KEY);
    const map: Record<string, string> = raw ? (JSON.parse(raw) as Record<string, string>) : {};
    map[jobId] = assignee;
    window.localStorage.setItem(JOB_ASSIGNEES_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

// shortcut: backend POST /api/v1/jobs/ only accepts task_id and quantity; store extra job options locally
export function setStoredJobMeta(jobId: string, meta: JobCreationMeta): void {
  try {
    const raw = window.localStorage.getItem(JOB_META_STORAGE_KEY);
    const map: Record<string, JobCreationMeta> = raw
      ? (JSON.parse(raw) as Record<string, JobCreationMeta>)
      : {};
    map[jobId] = meta;
    window.localStorage.setItem(JOB_META_STORAGE_KEY, JSON.stringify(map));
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

export async function deleteJobApi(jobId: string): Promise<void> {
  await apiClient.delete(`/v1/jobs/${jobId}/`);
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

export async function assignJobApi(jobId: string, assigneeId: number): Promise<BackendJob> {
  const { data } = await apiClient.post<BackendJob>(`/v1/jobs/${jobId}/assign/`, {
    assignee_id: assigneeId,
  });
  return data;
}

export async function transitionJobApi(
  jobId: string,
  payload: { action: BackendWorkflowAction; assignee_id?: number },
): Promise<BackendJob> {
  const { data } = await apiClient.post<BackendJob>(`/v1/jobs/${jobId}/workflow/`, payload);
  return data;
}

export async function listJobQcApi(
  jobId: string,
  status?: BackendQCStatus,
): Promise<BackendQCImage[]> {
  const { data } = await apiClient.get<BackendQCImage[]>(`/v1/jobs/${jobId}/qc/`, {
    params: status ? { status } : undefined,
  });
  return data;
}

export async function listImageQcEventsApi(
  jobId: string,
  imageId: string,
): Promise<BackendQCEvent[]> {
  const { data } = await apiClient.get<BackendQCEvent[]>(
    `/v1/jobs/${jobId}/images/${imageId}/qc/`,
  );
  return data;
}

export async function submitImageQcApi(
  jobId: string,
  imageId: string,
  payload: { decision: 'accepted' | 'rejected' | 'resubmitted'; comment?: string },
): Promise<BackendQCEvent> {
  const { data } = await apiClient.post<BackendQCEvent>(
    `/v1/jobs/${jobId}/images/${imageId}/qc/`,
    payload,
  );
  return data;
}
