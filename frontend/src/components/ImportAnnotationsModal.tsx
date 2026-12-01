import { useState } from 'react'
import type { FormEvent } from 'react'
import { importAnnotations } from '../api/client'
import type { AnnotationImportMode, AnnotationImportResult, Scope } from '../api/types'
import Modal from './Modal'

/**
 * "Import annotations": add/replace annotations of an existing project or job
 * from an annotations.json file. For a job, only that job's images are matched.
 * Nothing is written unless the whole file is valid.
 */
export default function ImportAnnotationsModal(props: {
  scope: Scope
  /** Project name or "Job #1 — Street Sign OCR". */
  title: string
  onClose: () => void
  onDone: () => void
}) {
  const { scope, title, onClose, onDone } = props
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<AnnotationImportMode>('merge')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<AnnotationImportResult | null>(null)

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!file) return setError('Chọn tệp annotations .json.')
    if (mode === 'replace' && !window.confirm(`Xóa toàn bộ nhãn hiện có của “${title}” rồi thay bằng nội dung tệp này?`)) return
    setBusy(true)
    setError('')
    try {
      const res = await importAnnotations(scope, file, mode)
      setResult(res)
      if (res.status === 'imported') onDone()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import thất bại.')
    } finally {
      setBusy(false)
    }
  }

  const ok = result?.status === 'imported'

  return (
    <Modal title={`Import annotations — ${title}`} onClose={onClose} busy={busy}>
      <form onSubmit={onSubmit}>
        <label className="f">
          Annotations file (.json, annotation-platform v1) <span className="req">*</span>
          <input type="file" accept=".json,application/json" disabled={busy || ok}
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(''); setResult(null) }} />
        </label>
        <fieldset className="modes" disabled={busy || ok}>
          <legend className="f">Chế độ</legend>
          <label className="check">
            <input type="radio" name="mode" checked={mode === 'merge'} onChange={() => setMode('merge')} />
            Keep existing annotations (thêm mới, bỏ qua nhãn trùng)
          </label>
          <label className="check">
            <input type="radio" name="mode" checked={mode === 'replace'} onChange={() => setMode('replace')} />
            Replace existing annotations (xóa nhãn hiện có trước)
          </label>
        </fieldset>
        <p className="hint spaced">
          Ảnh được khớp theo tên <code>images/&lt;image-id&gt;_tên</code> (file từ Export) hoặc theo tên ảnh gốc nếu không trùng
          {scope.kind === 'job' ? ', và chỉ trong các ảnh của job này.' : '.'}
        </p>
        {error && <div className="note r" role="alert">{error}</div>}
        {result?.status === 'imported' && (
          <div className="note g" role="status">
            Import thành công: thêm {result.added} nhãn, bỏ qua {result.skipped_duplicates} nhãn trùng
            {result.deleted > 0 ? `, xóa ${result.deleted} nhãn cũ` : ''}.
          </div>
        )}
        {result?.status === 'failed' && (
          <>
            <div className="note r" role="alert">
              Không import được ({result.summary.errors_count} lỗi). Chưa có nhãn nào bị thay đổi.
            </div>
            <ul className="errlist">
              {result.errors.map((er, i) => (
                <li key={i}>• [{er.location}] {er.message}</li>
              ))}
            </ul>
          </>
        )}
        <div className="actions end">
          <button type="button" className="btn" onClick={onClose} disabled={busy}>{ok ? 'Close' : 'Cancel'}</button>
          {!ok && <button className="btn primary" disabled={busy}>{busy ? 'Đang import…' : 'Import annotations'}</button>}
        </div>
      </form>
    </Modal>
  )
}
