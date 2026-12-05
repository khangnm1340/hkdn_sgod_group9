import { useEffect, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import { cancelRequest, importProjectDataset, waitForRequest } from '../api/client'
import type { Dataset, RequestInfo } from '../api/types'
import FormatSelect, { AUTO_FORMAT, DEFAULT_FORMAT } from './FormatSelect'
import Modal from './Modal'
import RequestProgress from './RequestProgress'
import ValidationReport from './ValidationReport'

type Phase = 'form' | 'uploading' | 'processing' | 'finished' | 'failed'

const ACCEPT = '.zip,.jpg,.jpeg,.png'
const IMAGE = /\.(jpe?g|png)$/i

/** Exactly one file: a .zip (any format) or one JPG/PNG image. Returns an error message or ''. */
export function checkDatasetFiles(picked: File[], format: string): string {
  if (picked.length !== 1) return 'Chỉ chọn 1 tệp: một file .zip hoặc một ảnh JPG/PNG.'
  const f = picked[0]
  if (IMAGE.test(f.name)) {
    return format === AUTO_FORMAT || format === DEFAULT_FORMAT
      ? '' : `1 ảnh lẻ không có nhãn ${format}: chọn Import format = Auto hoặc Label Space 1.0, hoặc chọn file .zip.`
  }
  if (!/\.zip$/i.test(f.name)) return `"${f.name}" không được hỗ trợ: chỉ nhận 1 file .zip hoặc 1 ảnh JPG/PNG.`
  return ''
}

export function DropZone({ files, error, disabled, onPick }: {
  files: File[]; error: string; disabled?: boolean; onPick: (files: File[]) => void
}) {
  const [hot, setHot] = useState(false)
  const onDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault()
    setHot(false)
    if (!disabled) onPick(Array.from(e.dataTransfer.files))
  }
  return (
    <>
      <label className={`drop figma${hot ? ' hot' : ''}${error ? ' bad' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setHot(true) }} onDragLeave={() => setHot(false)} onDrop={onDrop}>
        <input type="file" accept={ACCEPT} disabled={disabled}
          onChange={(e) => onPick(Array.from(e.target.files ?? []))} />
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 16V4M7 9l5-5 5 5M4 16v4h16v-4" />
        </svg>
        {files.length > 0 ? (
          <>
            <b>{files[0].name}</b>
            <span className="mono">Bấm để chọn lại</span>
          </>
        ) : (
          <>
            <b>Click or drag files to this area</b>
            <span className="mono">You can upload one archive (.zip, up to 25 GB) or one image (JPG/PNG)</span>
          </>
        )}
      </label>
      {error && <small className="field-err">{error}</small>}
    </>
  )
}

/**
 * "Import dataset" into an existing project, like CVAT: choose the format and a
 * file -> upload (202 rq_id) -> poll the request until finished / failed.
 */
export default function ImportDatasetModal({ project, onClose, onDone }: {
  project: Dataset; onClose: () => void; onDone: () => void
}) {
  const [format, setFormat] = useState(AUTO_FORMAT)
  const [files, setFiles] = useState<File[]>([])
  const [fileError, setFileError] = useState('')
  const [phase, setPhase] = useState<Phase>('form')
  const [upload, setUpload] = useState(0)
  const [request, setRequest] = useState<RequestInfo | null>(null)
  const [error, setError] = useState('')
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const busy = phase === 'uploading' || phase === 'processing'

  async function onOk() {
    const problem = files.length ? checkDatasetFiles(files, format) : 'Chọn tệp dataset để import.'
    setFileError(problem)
    if (problem) return
    setError('')
    setRequest(null)
    setPhase('uploading')
    try {
      const { rq_id } = await importProjectDataset(project.id, files, format, setUpload)
      setPhase('processing')
      abort.current = new AbortController()
      const done = await waitForRequest(rq_id, setRequest, abort.current.signal)
      setPhase(done.status === 'finished' ? 'finished' : 'failed')
      if (done.status === 'finished') onDone()
    } catch (err) {
      if (abort.current?.signal.aborted) return
      setError(err instanceof Error ? err.message : 'Import thất bại.')
      setPhase('form')
    }
  }

  return (
    <Modal title={`Import dataset to project “${project.name}”`} onClose={onClose} className="wide">
      <label className="f">
        Import format
        <FormatSelect kind="importers" value={format} disabled={busy || phase === 'finished'}
          onChange={(v) => { setFormat(v); setFileError('') }} />
      </label>
      <p className="hint">
        Label của project: {project.labels.map((l) => l.name).join(', ')} — mọi label trong tệp phải có trong danh sách này.
      </p>
      <DropZone files={files} error={fileError} disabled={busy || phase === 'finished'}
        onPick={(p) => { if (p.length) { setFiles(p.slice(0, 1)); setFileError(checkDatasetFiles(p, format)); setPhase('form') } }} />

      {phase === 'uploading' && <RequestProgress request={null} uploadPercent={upload} />}
      {(phase === 'processing' || phase === 'finished' || phase === 'failed') && <RequestProgress request={request} />}
      {phase === 'failed' && request?.report && <ValidationReport report={request.report} />}
      {error && <div className="note r" role="alert">{error}</div>}

      <div className="actions end">
        {phase === 'processing' && request?.cancellable && (
          <button type="button" className="btn" onClick={() => cancelRequest(request.id).catch((e) => setError(e.message))}>
            Hủy import
          </button>
        )}
        <button type="button" className="btn" onClick={onClose}>
          {busy ? 'Chạy nền' : 'Close'}
        </button>
        {phase !== 'finished' && (
          <button type="button" className="btn primary" disabled={busy} onClick={onOk}>
            {phase === 'failed' ? 'Import lại' : 'OK'}
          </button>
        )}
      </div>
      {busy && <p className="hint">Có thể đóng hộp thoại: request vẫn chạy trên server (xem lại hoặc hủy trong trang Requests).</p>}
    </Modal>
  )
}
