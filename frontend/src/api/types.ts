export type Role = 'owner' | 'annotator' | 'reviewer'

export interface User {
  id: number | string
  email: string
  first_name: string
  last_name: string
}

/** A task label from "Create New Task" (name, shape, colour). */
export interface Label {
  name: string
  shape: 'any' | 'rectangle'
  color: string
}

export interface Dataset {
  id: string
  name: string
  description: string
  current_user_role: Role
  image_count: number
  /** "uploading" until the task has its first image, then "ready". */
  status?: 'uploading' | 'ready'
  annotation_count: number
  total_size_bytes: number
  /** Images not yet assigned to any job. */
  unassigned_count: number
  job_count: number
  /** Number of the last job created; the next one is job_seq + 1. */
  job_seq: number
  labels: Label[]
  /** Người tạo task. */
  created_by_user: UserBrief | null
  created_at: string
  updated_at: string
}

export interface Paginated<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export interface ValidationIssue {
  location: string
  code: string
  message: string
}

export interface ImportSummary {
  images_found: number
  annotations_found: number
  ocr_regions: number
  face_regions: number
  errors_count: number
  warnings_count: number
}

export interface ImportReport {
  import_id: string
  status: 'validated' | 'failed' | 'imported'
  batch_name: string
  dataset_name: string
  summary: ImportSummary
  errors: ValidationIssue[]
  warnings: ValidationIssue[]
  expires_at: string
}

export interface ConfirmResult {
  dataset: { id: string; name: string }
  image_count: number
  annotation_count: number
}

export type AnnotationImportMode = 'merge' | 'replace'

export interface AnnotationImportResult {
  status: 'imported' | 'failed'
  mode: AnnotationImportMode
  summary: ImportSummary
  errors: ValidationIssue[]
  added: number
  skipped_duplicates: number
  deleted: number
}

// ---------------------------------------------------------------- jobs

export interface UserBrief {
  id: number
  email: string
  name: string
}

export type JobStage = 'worker' | 'reviewer'
export type JobStatus = 'in_progress' | 'rejected' | 'completed'
export type ReviewStatus = 'unlabeled' | 'pending' | 'approved' | 'rejected'

export interface Job {
  id: string
  seq: number
  dataset: { id: string; name: string }
  assignee: UserBrief
  /** Người được giao làm job (worker); same user as ``assignee``. */
  worker: UserBrief
  /** Người tạo job. */
  created_by: UserBrief | null
  stage: JobStage
  status: JobStatus
  quantity: number
  image_count: number
  approved_count: number
  created_at: string
  updated_at: string
  current_user_role: Role
  /** Owner of the task: may create jobs, delete images. */
  can_manage: boolean
  /** Owner or assignee: may change status, edit and import annotations. */
  can_edit: boolean
}

export interface JobCreateInput {
  dataset: string
  assignee: number
  stage: JobStage
  status: JobStatus
  quantity: number
}

export interface JobImage {
  id: string
  original_filename: string
  width: number
  height: number
  size_bytes: number
  review_status: ReviewStatus
  ocr_count: number | null
  face_count: number | null
  job_id: string | null
  can_edit: boolean
  can_review: boolean
  can_delete: boolean
}

export type AnnotationKind = 'ocr' | 'face'

/** One box in the editor; bbox is [x, y, width, height] in image pixels. */
export interface EditorAnnotation {
  id?: string
  kind: AnnotationKind
  bbox: [number, number, number, number]
  transcription?: string
}

export interface ImageAnnotations {
  image: JobImage
  annotations: EditorAnnotation[]
}

/** What an export / annotation import applies to. */
export type Scope = { kind: 'dataset' | 'job'; id: string }

// ---------------------------------------------------------------- CVAT-style dataset import / export

export interface DatasetFormat {
  name: string
  ext: string
  description: string
}

export interface Formats {
  importers: DatasetFormat[]
  exporters: DatasetFormat[]
}

export type RequestStatus = 'queued' | 'started' | 'finished' | 'failed'

/** Report of a dataset import (same shape as the validate report, without batch fields). */
export interface DatasetReport {
  status: 'validated' | 'failed'
  /** Format used (the detected one when the request said "auto"). */
  format?: string
  summary: ImportSummary
  errors: ValidationIssue[]
  warnings: ValidationIssue[]
}

/** GET /requests/{rq_id}/ — a background import or export (like CVAT's /api/requests). */
export interface RequestInfo {
  id: string
  status: RequestStatus
  /** 0..1 */
  progress: number
  message: string
  operation: {
    type: 'import:dataset' | 'export:dataset'
    target: 'task' | 'job'
    task_id: string
    job_id?: string | null
    format: string
    save_images?: boolean
    filename?: string
  }
  created_date: string
  started_date: string | null
  finished_date: string | null
  expiry_date: string | null
  /** Export only: where to download the finished ZIP. */
  result_url: string | null
  /** Import only: the task the data went into. */
  result_id: string | null
  report: DatasetReport | null
  /** queued / started: POST /requests/{id}/cancel/ stops it (like CVAT). */
  cancellable?: boolean
}

/** One image of a task, from GET/POST /tasks/{id}/images/ (local image upload). */
export interface TaskImage {
  id: string
  filename: string
  width: number
  height: number
  /** 0-based position inside the task */
  ordinal: number
  size: number
  checksum: string
}

export interface TaskImageUploadResult {
  images: TaskImage[]
  task_status: 'uploading' | 'ready'
}
