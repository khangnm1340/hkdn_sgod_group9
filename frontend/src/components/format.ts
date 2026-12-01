import type { JobStage, JobStatus, ReviewStatus } from '../api/types'

export const JOB_STATUS: Record<JobStatus, { label: string; cls: string }> = {
  in_progress: { label: 'In Progress', cls: 'st-progress' },
  rejected: { label: 'Rejected', cls: 'st-rejected' },
  completed: { label: 'Completed', cls: 'st-completed' },
}
export const JOB_STATUS_ORDER: JobStatus[] = ['in_progress', 'rejected', 'completed']

export const STAGE_LABEL: Record<JobStage, string> = { worker: 'Worker', reviewer: 'Reviewer' }

export const REVIEW_STATUS: Record<ReviewStatus, { label: string; cls: string }> = {
  unlabeled: { label: 'Unlabeled', cls: 'rv-unlabeled' },
  pending: { label: 'Pending', cls: 'rv-pending' },
  approved: { label: 'Approved', cls: 'rv-approved' },
  rejected: { label: 'Rejected', cls: 'rv-rejected' },
}

/** 25/11/2026 9:47 */
export function formatDateTime(iso: string | Date): string {
  const d = typeof iso === 'string' ? new Date(iso) : iso
  const z = (n: number) => String(n).padStart(2, '0')
  return `${z(d.getDate())}/${z(d.getMonth() + 1)}/${d.getFullYear()}  ${d.getHours()}:${z(d.getMinutes())}`
}

/** 276 KB / 1.4 MB */
export function formatSize(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`
}

/** "Updated 4h ago" style, as in the Figma project cards. */
export function ago(iso: string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000))
  if (mins < 1) return 'just now'
  if (mins < 60) return `${mins}m ago`
  if (mins < 60 * 24) return `${Math.round(mins / 60)}h ago`
  return `${Math.round(mins / 1440)}d ago`
}
