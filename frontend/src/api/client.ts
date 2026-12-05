/**
 * Small API client for /api/v1 (docs/database-and-api-spec.md section 4).
 * The access token is kept in memory; the refresh token in sessionStorage so a
 * page reload does not force a new login but closing the tab does.
 */
import type {
  AnnotationImportMode, AnnotationImportResult, ConfirmResult, Dataset, EditorAnnotation, Formats,
  ImageAnnotations, ImportReport, RequestInfo, Job, JobCreateInput, JobImage, JobStatus, Label, Paginated, ReviewStatus,
  Scope, TaskImage, TaskImageUploadResult, User, UserBrief,
} from './types'

export const API_BASE: string =
  import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000/api/v1'

const REFRESH_KEY = 'ls.refresh'

let accessToken: string | null = null

export class ApiError extends Error {
  status: number
  code: string
  /** Per-item validation errors, when the server sends them. */
  details: { location: string; code: string; message: string }[] = []
  /** Form field the error is about (register / profile / password reset), when the server says. */
  field?: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

function readRefresh(): string | null {
  try {
    return sessionStorage.getItem(REFRESH_KEY)
  } catch {
    return null
  }
}

function writeRefresh(token: string | null) {
  try {
    if (token) sessionStorage.setItem(REFRESH_KEY, token)
    else sessionStorage.removeItem(REFRESH_KEY)
  } catch {
    /* storage unavailable: user simply logs in again after reload */
  }
}

export function hasSession(): boolean {
  return accessToken !== null || readRefresh() !== null
}

export function logout() {
  accessToken = null
  writeRefresh(null)
}

async function toApiError(res: Response): Promise<ApiError> {
  let code = 'error'
  let message = `Yêu cầu thất bại (HTTP ${res.status}).`
  let field: string | undefined
  try {
    const body = await res.json()
    if (body?.error) {
      code = body.error.code ?? code
      message = body.error.message ?? message
      field = body.error.field
    }
  } catch {
    /* non-JSON error body */
  }
  const err = new ApiError(res.status, code, message)
  err.field = field
  return err
}

async function refreshAccess(): Promise<boolean> {
  const refresh = readRefresh()
  if (!refresh) return false
  const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh }),
  })
  if (!res.ok) {
    logout()
    return false
  }
  const data = (await res.json()) as { access: string; refresh?: string }
  accessToken = data.access
  if (data.refresh) writeRefresh(data.refresh)
  return true
}

/** fetch() with Bearer auth and a single transparent token refresh on 401. */
async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const run = () => {
    const headers = new Headers(init.headers)
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`)
    return fetch(`${API_BASE}${path}`, { ...init, headers })
  }
  if (!accessToken) await refreshAccess()
  let res = await run()
  if (res.status === 401 && (await refreshAccess())) res = await run()
  return res
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await authFetch(path, init)
  if (!res.ok) throw await toApiError(res)
  return (await res.json()) as T
}

const sendJson = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

const scopePath = (s: Scope) => (s.kind === 'job' ? `/jobs/${s.id}` : `/datasets/${s.id}`)

export async function login(email: string, password: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/token/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!res.ok) {
    throw res.status === 401
      ? new ApiError(401, 'invalid_credentials', 'Email hoặc mật khẩu không đúng.')
      : await toApiError(res)
  }
  const data = (await res.json()) as { access: string; refresh: string }
  accessToken = data.access
  writeRefresh(data.refresh)
}

export const getMe = () => json<User>('/auth/me/')

/** Create Account: the backend creates the user and answers with tokens, so the user is signed in. */
export async function register(input: {
  email: string; password: string; first_name: string; last_name: string
}): Promise<User> {
  const res = await fetch(`${API_BASE}/auth/register/`, sendJson('POST', input))
  if (!res.ok) throw await toApiError(res)
  const data = (await res.json()) as { user: User; access: string; refresh: string }
  accessToken = data.access
  writeRefresh(data.refresh)
  return data.user
}

/** Forgot Password: always succeeds for a well-formed email (the server does not say if it exists). */
export async function requestPasswordReset(email: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/password-reset/`, sendJson('POST', { email }))
  if (!res.ok) throw await toApiError(res)
}

export async function confirmPasswordReset(uid: string, token: string, password: string): Promise<void> {
  const res = await fetch(`${API_BASE}/auth/password-reset/confirm/`, sendJson('POST', { uid, token, password }))
  if (!res.ok) throw await toApiError(res)
}

export async function listDatasets(search = ''): Promise<Dataset[]> {
  const q = search.trim() ? `?search=${encodeURIComponent(search.trim())}` : ''
  const page = await json<Paginated<Dataset>>(`/datasets/${q}`)
  return page.results
}

/**
 * Upload the ZIP and get the validation report. Uses XMLHttpRequest because
 * fetch() cannot report upload progress.
 */
export function validateImport(
  files: File[],
  datasetName: string,
  onProgress: (percent: number) => void,
): Promise<ImportReport> {
  const send = (): Promise<{ status: number; body: unknown }> =>
    new Promise((resolve, reject) => {
      const form = new FormData()
      // One .zip goes in "file"; anything else (images / a JSON file) goes in "files".
      const single = files.length === 1 && /\.zip$/i.test(files[0].name)
      if (single) form.append('file', files[0])
      else files.forEach((f) => form.append('files', f))
      form.append('dataset_name', datasetName)
      const xhr = new XMLHttpRequest()
      xhr.open('POST', `${API_BASE}/imports/validate/`)
      if (accessToken) xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`)
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100))
      }
      xhr.onerror = () =>
        reject(new ApiError(0, 'network_error', 'Không kết nối được tới máy chủ.'))
      xhr.onload = () => {
        let body: unknown = null
        try {
          body = JSON.parse(xhr.responseText)
        } catch {
          /* ignore */
        }
        resolve({ status: xhr.status, body })
      }
      xhr.send(form)
    })

  const run = async (): Promise<ImportReport> => {
    let r = await send()
    if (r.status === 401 && (await refreshAccess())) r = await send()
    if (r.status >= 200 && r.status < 300) return r.body as ImportReport
    const err = (r.body as { error?: { code?: string; message?: string } } | null)?.error
    throw new ApiError(r.status, err?.code ?? 'error', err?.message ?? `Yêu cầu thất bại (HTTP ${r.status}).`)
  }
  return (async () => {
    if (!accessToken) await refreshAccess()
    return run()
  })()
}

export const confirmImport = (importId: string, description = '', labels?: Label[]) =>
  json<ConfirmResult>(`/imports/${importId}/confirm/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(labels ? { description, labels } : { description }),
  })

export const updateMe = (patch: { first_name?: string; last_name?: string; password?: string }) =>
  json<User>('/auth/me/', sendJson('PATCH', patch))

export function importAnnotations(
  scope: Scope,
  file: File,
  mode: AnnotationImportMode,
): Promise<AnnotationImportResult> {
  const form = new FormData()
  form.append('file', file)
  form.append('mode', mode)
  return json<AnnotationImportResult>(`${scopePath(scope)}/annotations/import/`, {
    method: 'POST',
    body: form,
  })
}

/** Download the export ZIP and hand it to the browser as a file save. */
export async function downloadExport(
  scope: Scope,
  fallbackName: string,
  includeImages = true,
): Promise<string> {
  const res = await authFetch(`${scopePath(scope)}/export/?include_images=${includeImages}`)
  if (!res.ok) throw await toApiError(res)
  const blob = await res.blob()
  const match = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
  return filename
}

// ---------------------------------------------------------------- tasks / users / jobs

export const getDataset = (id: string) => json<Dataset>(`/datasets/${id}/`)

export const listUsers = () => json<UserBrief[]>('/users/')

export const listJobs = (datasetId = '') =>
  json<Job[]>(`/jobs/${datasetId ? `?dataset=${encodeURIComponent(datasetId)}` : ''}`)

export const getJob = (id: string) => json<Job>(`/jobs/${id}/`)

export const createJob = (input: JobCreateInput) => json<Job>('/jobs/', sendJson('POST', input))

export const updateJobStatus = (id: string, status: JobStatus) =>
  json<Job>(`/jobs/${id}/`, sendJson('PATCH', { status }))

export const listJobImages = (jobId: string) =>
  json<{ job: Job; results: JobImage[] }>(`/jobs/${jobId}/images/`)

/** Owner only. Removes the task with its images, annotations, jobs and export files. */
export async function deleteTask(id: string): Promise<void> {
  const res = await authFetch(`/tasks/${id}/`, { method: 'DELETE' })
  if (!res.ok) throw await toApiError(res)
}

export async function deleteImage(id: string): Promise<void> {
  const res = await authFetch(`/images/${id}/`, { method: 'DELETE' })
  if (!res.ok) throw await toApiError(res)
}

/**
 * The original image as an object URL. <img src> cannot send the Bearer
 * token, so the file is fetched with auth; call URL.revokeObjectURL when done.
 */
export async function fetchImageUrl(id: string, signal?: AbortSignal): Promise<string> {
  const res = await authFetch(`/images/${id}/file/`, { signal })
  if (!res.ok) throw await toApiError(res)
  return URL.createObjectURL(await res.blob())
}

export const getImageAnnotations = (id: string) => json<ImageAnnotations>(`/images/${id}/annotations/`)

/** Replace all boxes of an image. A 400 carries per-box errors in ApiError.details. */
export async function saveImageAnnotations(id: string, annotations: EditorAnnotation[]): Promise<ImageAnnotations> {
  const body = annotations.map(({ kind, bbox, transcription }) =>
    kind === 'ocr' ? { kind, bbox, transcription: transcription ?? '' } : { kind, bbox })
  const res = await authFetch(`/images/${id}/annotations/`, sendJson('PUT', { annotations: body }))
  if (res.ok) return (await res.json()) as ImageAnnotations
  const err = await toApiError(res.clone())
  try {
    const raw = await res.json()
    err.details = Array.isArray(raw?.error?.details) ? raw.error.details : []
  } catch {
    /* non-JSON body */
  }
  throw err
}

export const reviewImage = (id: string, decision: Extract<ReviewStatus, 'approved' | 'rejected'>) =>
  json<{ id: string; review_status: ReviewStatus; job_status: JobStatus | null }>(
    `/images/${id}/review/`, sendJson('POST', { decision }))

// ---------------------------------------------------------------- CVAT-style task dataset API
// POST /tasks/ -> POST /tasks/{id}/dataset/import/ (202 rq_id) -> poll GET /requests/{rq_id}/
// POST /tasks/{id}/dataset/export/ (202 rq_id) -> poll -> GET result_url

export const getFormats = () => json<Formats>('/server/annotation/formats/')

export const getAbout = () =>
  json<{ name: string; version: string; pid: number; database: string; storage: string }>('/server/about/')

export const createTask = (input: { name: string; description: string; labels: Label[] }) =>
  json<Dataset>('/tasks/', sendJson('POST', input))

/** Size of one PATCH when sending a dataset file in chunks (server limit: UPLOAD_CHUNK_MAX_MB, 100 MB). */
export const UPLOAD_CHUNK_BYTES = 16 * 1024 * 1024
const TUS = '1.0.0'

const sleep = (ms: number) => new Promise((res) => setTimeout(res, ms))

/** base64 of a UTF-8 string (TUS Upload-Metadata values are base64). */
function b64(text: string): string {
  let bin = ''
  for (const byte of new TextEncoder().encode(text)) bin += String.fromCharCode(byte)
  return btoa(bin)
}

export const getUpload = (uploadId: string) =>
  json<{ id: string; filename: string; offset: number; length: number }>(`/uploads/${uploadId}/`)

/**
 * Send one file to the server in chunks, like CVAT's TUS uploads:
 *   POST /tasks/{id}/dataset/uploads/ (Upload-Length) -> upload id
 *   PATCH /uploads/{id}/ (Upload-Offset + chunk) ... until the whole file is there.
 * A failed chunk (network drop, server restart) is retried: the client asks the server how
 * much arrived and continues from there, so a 25 GB file never starts over.
 */
export async function uploadInChunks(
  taskId: string, file: File, onProgress: (percent: number) => void, signal?: AbortSignal,
): Promise<string> {
  const created = await json<{ id: string; offset: number }>(`/tasks/${taskId}/dataset/uploads/`, {
    method: 'POST',
    headers: { 'Tus-Resumable': TUS, 'Upload-Length': String(file.size), 'Upload-Metadata': `filename ${b64(file.name)}` },
    signal,
  })
  let offset = created.offset
  let failures = 0
  onProgress(0)
  while (offset < file.size) {
    if (signal?.aborted) throw new ApiError(0, 'aborted', 'Đã hủy tải lên.')
    const chunk = file.slice(offset, offset + UPLOAD_CHUNK_BYTES)
    try {
      const res = await authFetch(`/uploads/${created.id}/`, {
        method: 'PATCH',
        headers: { 'Tus-Resumable': TUS, 'Upload-Offset': String(offset), 'Content-Type': 'application/offset+octet-stream' },
        body: chunk,
        signal,
      })
      if (res.status === 409) {
        // the server has a different offset (an earlier chunk partly arrived): continue from it
        offset = (await getUpload(created.id)).offset
        continue
      }
      if (!res.ok) throw await toApiError(res)
      const next = Number(res.headers.get('Upload-Offset'))
      offset = Number.isFinite(next) && next > offset ? next : offset + chunk.size
      failures = 0
    } catch (err) {
      if (signal?.aborted) throw new ApiError(0, 'aborted', 'Đã hủy tải lên.')
      // 4xx other than a lost connection: a real error (too large, no permission…)
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) throw err
      failures += 1
      if (failures > 5) {
        throw new ApiError(0, 'network_error', 'Mất kết nối khi tải lên (đã thử lại 5 lần). Kiểm tra mạng / backend rồi thử lại.')
      }
      await sleep(1000 * failures)
      try {
        offset = (await getUpload(created.id)).offset // resume from what the server kept
      } catch {
        /* server still unreachable: retry the same chunk */
      }
    }
    onProgress(Math.min(100, Math.floor((offset / file.size) * 100)))
  }
  return created.id
}

/**
 * Start "Import dataset": one .zip (any format, or format=auto) or one JPG/PNG image.
 * The file is sent in chunks first (any size up to the server limit, 25 GB by default),
 * then the import request starts with ?upload_id= (202 {rq_id}).
 */
export async function importTaskDataset(
  taskId: string, files: File[], format: string, onProgress: (percent: number) => void, signal?: AbortSignal,
): Promise<{ rq_id: string }> {
  const file = files[0] // exactly one .zip or one JPG/PNG
  const uploadId = await uploadInChunks(taskId, file, onProgress, signal)
  const q = new URLSearchParams({ format, filename: file?.name ?? '', upload_id: uploadId })
  return json<{ rq_id: string }>(`/tasks/${taskId}/dataset/import/?${q}`, { method: 'POST' })
}

/** Start "Export dataset" of a task, or of one job's images (CVAT "Export job dataset"). */
export function exportDataset(
  target: { kind: 'task' | 'job'; id: string }, format: string, saveImages: boolean, filename: string,
) {
  const q = new URLSearchParams({ format, save_images: String(saveImages), filename })
  const base = target.kind === 'job' ? 'jobs' : 'tasks'
  // reused = an export of the unchanged task already finished: its ZIP is used again (CVAT export cache)
  return json<{ rq_id: string; reused?: boolean }>(`/${base}/${target.id}/dataset/export/?${q}`, { method: 'POST' })
}

export const exportTaskDataset = (taskId: string, format: string, saveImages: boolean, filename: string) =>
  exportDataset({ kind: 'task', id: taskId }, format, saveImages, filename)

export const getRequest = (rqId: string) => json<RequestInfo>(`/requests/${rqId}/`)

export const listRequests = () => json<{ results: RequestInfo[] }>('/requests/')

/** Cancel a queued or running import/export (409 when it already ended). */
export const cancelRequest = (rqId: string) => json<RequestInfo>(`/requests/${rqId}/cancel/`, { method: 'POST' })

/** Poll GET /requests/{rq_id}/ every second until finished or failed (like CVAT's UI). */
export async function waitForRequest(
  rqId: string, onUpdate: (r: RequestInfo) => void, signal?: AbortSignal,
): Promise<RequestInfo> {
  for (;;) {
    if (signal?.aborted) throw new ApiError(0, 'aborted', 'Đã dừng theo dõi request.')
    const r = await getRequest(rqId)
    onUpdate(r)
    if (r.status === 'finished' || r.status === 'failed') return r
    await new Promise((res) => setTimeout(res, 1000))
  }
}

/** Download a finished export (result_url) with auth and save it as a file. */
export async function downloadResult(resultUrl: string, fallbackName: string): Promise<string> {
  const path = resultUrl.replace(/^.*?\/api\/v1/, '')
  const res = await authFetch(path)
  if (!res.ok) throw await toApiError(res)
  const blob = await res.blob()
  const match = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') ?? '')
  const filename = match?.[1] ?? fallbackName
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
  return filename
}

/** POST /tasks/{id}/images/ (multipart "files"): add local JPG/PNG images to a task. */
export const uploadTaskImages = (taskId: string, files: File[]) => {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  return json<TaskImageUploadResult>(`/tasks/${taskId}/images/`, { method: 'POST', body: form })
}

/** GET /tasks/{id}/images/: the task's images in upload order. */
export const listTaskImages = (taskId: string) => json<TaskImage[]>(`/tasks/${taskId}/images/`)
