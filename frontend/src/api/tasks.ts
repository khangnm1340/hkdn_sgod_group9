import { apiClient } from '../lib/api-client';
import { resolveEditorMode, type EditorMode } from '../lib/editor-utils';

export interface BackendUserBrief {
  id: number;
  email: string;
  name: string;
}

export interface BackendTask {
  id: string;
  name: string;
  description: string;
  segment_size?: number | null;
  created_by: number;
  created_by_user: BackendUserBrief | null;
  created_at: string;
  updated_at: string;
  can_manage: boolean;
  image_count: number;
  status: 'uploading' | 'ready';
  annotation_count: number;
  total_size_bytes: number;
  unassigned_count: number;
  job_count: number;
  job_seq: number;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface BackgroundRequestStatus {
  id: string;
  status: 'queued' | 'started' | 'finished' | 'failed';
  progress: number;
  message: string;
  result_url: string | null;
  report: unknown;
}

const TASK_MODES_STORAGE_KEY = 'label_space_task_modes';

// shortcut: backend Dataset model has no label_type column yet; persist user's OCR/Face choice in localStorage
export function getStoredTaskMode(taskId: string, fallbackName?: string): EditorMode {
  try {
    const raw = window.localStorage.getItem(TASK_MODES_STORAGE_KEY);
    if (raw) {
      const map = JSON.parse(raw) as Record<string, EditorMode>;
      if (map[taskId] === 'ocr' || map[taskId] === 'face') {
        return map[taskId];
      }
    }
  } catch {
    // ignore storage errors
  }
  return resolveEditorMode(fallbackName);
}

export function setStoredTaskMode(taskId: string, mode: EditorMode): void {
  try {
    const raw = window.localStorage.getItem(TASK_MODES_STORAGE_KEY);
    const map: Record<string, EditorMode> = raw ? (JSON.parse(raw) as Record<string, EditorMode>) : {};
    map[taskId] = mode;
    window.localStorage.setItem(TASK_MODES_STORAGE_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export async function listTasksApi(
  search?: string,
  organizationId?: string | null,
): Promise<BackendTask[]> {
  const params: Record<string, string> = {};
  if (search?.trim()) params.search = search.trim();
  if (organizationId) params.organization_id = organizationId;
  const { data } = await apiClient.get<PaginatedResponse<BackendTask>>('/v1/tasks/', {
    params: Object.keys(params).length > 0 ? params : undefined,
  });
  return data.results ?? [];
}

export async function getTaskApi(taskId: string): Promise<BackendTask> {
  const { data } = await apiClient.get<BackendTask>(`/v1/tasks/${taskId}/`);
  return data;
}

export async function createTaskApi(payload: {
  name: string;
  description?: string;
  organization_id?: string | null;
  segment_size?: number | null;
}): Promise<BackendTask> {
  const { data } = await apiClient.post<BackendTask>('/v1/tasks/', payload);
  return data;
}

export async function autoLabelTaskApi(taskId: string): Promise<{
  task_id: string;
  job_count: number;
  pending: number;
  status: 'queued' | 'finished';
}> {
  const { data } = await apiClient.post<{
    task_id: string;
    job_count: number;
    pending: number;
    status: 'queued' | 'finished';
  }>(`/v1/tasks/${taskId}/auto-label/`);
  return data;
}

export async function deleteTaskApi(taskId: string): Promise<void> {
  await apiClient.delete(`/v1/tasks/${taskId}/`);
}

export async function uploadTaskImagesApi(
  taskId: string,
  files: File[],
): Promise<{ images: Array<{ id: string }>; task_status: string }> {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  const { data } = await apiClient.post<{ images: Array<{ id: string }>; task_status: string }>(
    `/v1/tasks/${taskId}/images/`,
    form,
  );
  return data;
}

export async function getRequestStatusApi(rqId: string): Promise<BackgroundRequestStatus> {
  const { data } = await apiClient.get<BackgroundRequestStatus>(`/v1/requests/${rqId}/`);
  return data;
}

export async function pollRequestUntilDone(
  rqId: string,
  timeoutMs = 120_000,
): Promise<BackgroundRequestStatus> {
  const startedAt = Date.now();
  while (Date.now() - startedAt < timeoutMs) {
    const status = await getRequestStatusApi(rqId);
    if (status.status === 'finished') return status;
    if (status.status === 'failed') {
      throw new Error(status.message || 'Background request failed.');
    }
    await new Promise((resolve) => window.setTimeout(resolve, 600));
  }
  throw new Error('Background request timed out.');
}

export async function importTaskDatasetApi(
  taskId: string,
  file: File,
  format = 'auto',
): Promise<BackgroundRequestStatus> {
  const form = new FormData();
  form.append('file', file);
  const { data } = await apiClient.post<{ rq_id: string }>(
    `/v1/tasks/${taskId}/dataset/import/`,
    form,
    { params: { format, filename: file.name } },
  );
  return pollRequestUntilDone(data.rq_id);
}

export async function exportTaskZipApi(
  taskId: string,
  taskName: string,
  saveImages = true,
): Promise<void> {
  const { data } = await apiClient.post<{ rq_id: string; reused?: boolean }>(
    `/v1/tasks/${taskId}/dataset/export/`,
    null,
    { params: { format: 'Label Space 1.0', save_images: saveImages } },
  );
  const done = await pollRequestUntilDone(data.rq_id);
  const downloadUrl =
    done.result_url ?? `/api/v1/tasks/${taskId}/dataset/download/?rq_id=${encodeURIComponent(data.rq_id)}`;
  const normalizedUrl = downloadUrl.startsWith('/api') ? downloadUrl.slice(4) : downloadUrl;
  const response = await apiClient.get<Blob>(normalizedUrl, { responseType: 'blob' });
  const blobUrl = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = blobUrl;
  link.download = `${taskName.replace(/[^A-Za-z0-9._-]+/g, '-').toLowerCase() || 'dataset'}.zip`;
  link.click();
  URL.revokeObjectURL(blobUrl);
}
