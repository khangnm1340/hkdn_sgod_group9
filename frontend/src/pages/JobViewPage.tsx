import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ApiError, deleteImage, listJobImages } from '../api/client'
import type { JobImage } from '../api/types'
import AuthImage from '../components/AuthImage'
import ExportDatasetModal from '../components/ExportDatasetModal'
import { REVIEW_STATUS, formatSize } from '../components/format'
import ImageEditorModal from '../components/ImageEditorModal'
import Modal from '../components/Modal'

type Dialog = { kind: 'export' } | { kind: 'editor'; image: JobImage } | { kind: 'delete'; image: JobImage } | null

function counts(i: JobImage): string {
  const ocr = i.ocr_count ?? 0
  const face = i.face_count ?? 0
  return ocr + face === 0 ? '0 annotations' : `${ocr} OCR · ${face} Face`
}

/** 08 · Jobs views: the images of one job, with editor, delete and export. */
export default function JobViewPage() {
  const { jobId = '' } = useParams()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['job-images', jobId], queryFn: () => listJobImages(jobId) })
  const [dialog, setDialog] = useState<Dialog>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['job-images', jobId] })
    qc.invalidateQueries({ queryKey: ['jobs'] })
    qc.invalidateQueries({ queryKey: ['datasets'] })
  }

  if (q.isPending) return <p className="hint">Đang tải…</p>
  if (q.isError) {
    return (
      <>
        <div className="note r" role="alert">
          {q.error instanceof ApiError && q.error.status === 404
            ? 'Job không tồn tại hoặc bạn không phải thành viên của project.' : q.error.message}
        </div>
        <Link className="btn" to="/jobs">← Jobs</Link>
      </>
    )
  }

  const { job, results: images } = q.data

  async function onDelete(image: JobImage) {
    setDeleting(true)
    setDeleteError('')
    try {
      await deleteImage(image.id)
      setDialog(null)
      refresh()
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Xóa thất bại.')
    } finally {
      setDeleting(false)
    }
  }

  return (
    <>
      <div className="row view-head">
        <div>
          <p className="hint job-no-muted">Job #{job.seq}</p>
          <h1>{job.dataset.name} — Images</h1>
          <p className="hint">Worker: <b>{job.worker.name}</b> · Created by: {job.created_by?.name ?? '—'}</p>
        </div>
        <button type="button" className="btn primary" onClick={() => setDialog({ kind: 'export' })}>Export ZIP</button>
      </div>
      <p className="count-chip">Images ({images.length})</p>

      {images.length === 0 && <p className="hint">Job này không còn ảnh nào.</p>}
      <div className="img-grid">
        {images.map((i) => {
          const st = REVIEW_STATUS[i.review_status]
          return (
            <div className="img-card" key={i.id}>
              <AuthImage imageId={i.id} alt={i.original_filename} className="thumb" />
              <div className="img-head">
                <b title={i.original_filename}>{i.original_filename}</b>
                <span className={`rv-badge ${st.cls}`}>{i.review_status === 'unlabeled' ? '' : '● '}{st.label}</span>
              </div>
              <p className="meta tight">{i.width} × {i.height} · {formatSize(i.size_bytes)}</p>
              <p className="meta tight">{counts(i)}</p>
              <div className="actions">
                <button type="button" className="btn outline" onClick={() => setDialog({ kind: 'editor', image: i })}>Open Editor</button>
                {i.can_delete && (
                  <button type="button" className="btn" onClick={() => { setDeleteError(''); setDialog({ kind: 'delete', image: i }) }}>Delete</button>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {dialog?.kind === 'export' && (
        <ExportDatasetModal
          target={{ kind: 'job', id: job.id, title: `Job #${job.seq} — ${job.dataset.name}`,
            fileBase: `${job.dataset.name}-job-${job.seq}`, imageCount: images.length }}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === 'editor' && (
        <ImageEditorModal
          imageId={dialog.image.id} imageName={dialog.image.original_filename}
          onClose={() => setDialog(null)} onChanged={refresh}
        />
      )}
      {dialog?.kind === 'delete' && (
        <Modal title="Delete Image?" onClose={() => setDialog(null)} busy={deleting} className="small">
          <p className="delete-text">
            Bạn có chắc chắn muốn xóa ảnh “{dialog.image.original_filename}”? Hành động này sẽ xóa vĩnh viễn tệp gốc và
            toàn bộ {(dialog.image.ocr_count ?? 0) + (dialog.image.face_count ?? 0)} annotations liên quan, không thể hoàn tác.
          </p>
          {deleteError && <div className="note r" role="alert">{deleteError}</div>}
          <div className="actions">
            <button type="button" className="btn" onClick={() => setDialog(null)} disabled={deleting}>Cancel</button>
            <button type="button" className="btn danger" onClick={() => onDelete(dialog.image)} disabled={deleting}>
              {deleting ? 'Đang xóa…' : 'Delete Image'}
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
