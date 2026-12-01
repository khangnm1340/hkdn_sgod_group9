import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { ApiError, createProject, importProjectDataset, waitForRequest } from '../api/client'
import type { Dataset, Label, RequestInfo } from '../api/types'
import ColorPicker from './ColorPicker'
import FormatSelect, { AUTO_FORMAT } from './FormatSelect'
import { DropZone, checkDatasetFiles } from './ImportDatasetModal'
import Modal from './Modal'
import RequestProgress from './RequestProgress'
import ValidationReport from './ValidationReport'

type Phase = 'form' | 'creating' | 'uploading' | 'processing' | 'done' | 'failed'
type LabelRow = Label & { key: number; error?: string }

const DEFAULT_COLOR = '#9ca3af'

let nextKey = 1
const newRow = (): LabelRow => ({ key: nextKey++, name: '', shape: 'any', color: DEFAULT_COLOR })

function PipetteIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="m2 22 1-1h3l9-9M3 21v-3l9-9" />
      <path d="m15 6 3.4-3.4a2.1 2.1 0 1 1 3 3L18 9l.4.4a2.1 2.1 0 1 1-3 3l-3.8-3.8a2.1 2.1 0 1 1 3-3z" />
    </svg>
  )
}

/**
 * "Create New Project" (Figma 05) with the CVAT flow behind it:
 *   1. POST /projects/ {name, description, labels}           -> 201 project
 *   2. POST /projects/{id}/dataset/import/?format=…  (file)  -> 202 {rq_id}
 *   3. GET /requests/{rq_id}/ every second                    -> finished | failed
 * If the import fails the project stays (as in CVAT); "Import lại" retries step 2 only.
 */
export default function CreateProjectModal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [phase, setPhase] = useState<Phase>('form')
  const [name, setName] = useState('')
  const [nameError, setNameError] = useState('')
  const [description, setDescription] = useState('')
  const [labels, setLabels] = useState<LabelRow[]>(() => [newRow()])
  const [picking, setPicking] = useState<number | null>(null)
  const [format, setFormat] = useState(AUTO_FORMAT)
  const [files, setFiles] = useState<File[]>([])
  const [fileError, setFileError] = useState('')
  const [error, setError] = useState('')
  const [upload, setUpload] = useState(0)
  const [project, setProject] = useState<Dataset | null>(null)
  const [request, setRequest] = useState<RequestInfo | null>(null)
  const firstLabel = useRef<HTMLInputElement>(null)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const busy = phase === 'creating' || phase === 'uploading' || phase === 'processing'
  const locked = busy || project !== null // name/labels are fixed once the project exists
  const editRow = (key: number, patch: Partial<LabelRow>) =>
    setLabels((rows) => rows.map((r) => (r.key === key ? { ...r, ...patch } : r)))

  /** Client-side checks that mirror the server's (Figma: red border + "Please specify a name"). */
  function validateForm(): boolean {
    let ok = true
    if (!project) {
      setNameError(name.trim() ? '' : 'Please specify a project name')
      if (!name.trim()) ok = false
      const seen = new Set<string>()
      // Like CVAT, labels are optional: leave every row empty and the dataset brings its labels.
      const allEmpty = labels.every((r) => !r.name.trim())
      const checked = labels.map((r) => {
        const n = r.name.trim()
        let err = ''
        if (!n && !allEmpty) err = 'Please specify a name'
        else if (seen.has(n.toLowerCase())) err = 'Label name is duplicated'
        seen.add(n.toLowerCase())
        if (err) ok = false
        return { ...r, error: err }
      })
      setLabels(checked)
      if (checked.some((r) => r.error)) firstLabel.current?.focus()
    }
    // The import file is optional too (CVAT: create the project, import a dataset later).
    const problem = files.length ? checkDatasetFiles(files, format) : (project ? 'Chọn tệp để import.' : '')
    setFileError(problem)
    return ok && !problem
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    setError('')
    if (!validateForm()) return
    let target = project
    try {
      if (!target) {
        setPhase('creating')
        target = await createProject({
          name: name.trim(), description: description.trim(),
          labels: labels.filter((r) => r.name.trim()).map(({ name: n, shape, color }) => ({ name: n.trim(), shape, color })),
        })
        setProject(target)
        onCreated()
        if (files.length === 0) {
          setPhase('done')
          return
        }
      }
      setRequest(null)
      setUpload(0)
      setPhase('uploading')
      const { rq_id } = await importProjectDataset(target.id, files, format, setUpload)
      setPhase('processing')
      abort.current = new AbortController()
      const done = await waitForRequest(rq_id, setRequest, abort.current.signal)
      setPhase(done.status === 'finished' ? 'done' : 'failed')
      onCreated()
    } catch (err) {
      if (abort.current?.signal.aborted) return
      setError(err instanceof Error ? err.message : 'Tạo project thất bại.')
      if (err instanceof ApiError && err.code === 'project_not_found') {
        // The server no longer has this project (e.g. in-memory backend restarted): allow creating it again.
        setProject(null)
        setPhase('form')
        return
      }
      setPhase(target ? 'failed' : 'form')
    }
  }

  const pickingRow = labels.find((r) => r.key === picking)

  return (
    <Modal title="Create New Project" onClose={onClose} busy={phase === 'creating'} className="wide project-modal">
      <form onSubmit={onSubmit} noValidate>
        <label className="f big">
          Project Name <span className="req">*</span>
          <input type="text" className="filled" value={name} maxLength={150} disabled={locked}
            aria-invalid={!!nameError} onChange={(e) => { setName(e.target.value); setNameError('') }} />
          {nameError && <small className="field-err">{nameError}</small>}
        </label>
        <label className="f big">
          Description
          <textarea value={description} rows={2} maxLength={2000} disabled={locked}
            onChange={(e) => setDescription(e.target.value)} />
        </label>

        <div className="f big">Label</div>
        {labels.map((row, i) => (
          <div className="label-row" key={row.key}>
            <div className="label-name">
              <input
                ref={i === 0 ? firstLabel : undefined} type="text" placeholder="Label Name" maxLength={60}
                aria-label={`Label name ${i + 1}`} aria-invalid={!!row.error} className={row.error ? 'invalid' : ''}
                value={row.name} disabled={locked}
                onChange={(e) => editRow(row.key, { name: e.target.value, error: '' })}
              />
              {row.error && <small className="field-err">{row.error}</small>}
            </div>
            <select className="label-shape" aria-label={`Label shape ${i + 1}`} value={row.shape}
              disabled={locked} onChange={(e) => editRow(row.key, { shape: e.target.value as Label['shape'] })}>
              <option value="any">Any</option>
              <option value="rectangle">Rectangle</option>
            </select>
            <button type="button" className="color-btn" aria-label={`Pick color for label ${i + 1} (${row.color})`}
              disabled={locked} onClick={() => setPicking(row.key)}>
              <i style={{ background: row.color }} />
              <PipetteIcon />
            </button>
            {labels.length > 1 && !locked && (
              <button type="button" className="link danger" aria-label={`Remove label ${i + 1}`}
                onClick={() => setLabels((rows) => rows.filter((r) => r.key !== row.key))}>×</button>
            )}
          </div>
        ))}
        {!locked && (
          <button type="button" className="link add-label" onClick={() => setLabels((rows) => [...rows, newRow()])}>
            + Add label
          </button>
        )}
        <p className="hint">
          Label “face” → khung khuôn mặt; label khác → vùng chữ OCR. Như CVAT: để trống thì project lấy label từ dataset
          import đầu tiên; đã khai báo thì mọi label trong tệp phải có ở đây.
        </p>

        <div className="f big">Import format</div>
        <FormatSelect kind="importers" value={format} disabled={busy || phase === 'done'}
          onChange={(v) => { setFormat(v); setFileError('') }} />

        <div className="f big">Import File <small className="hint">(không bắt buộc — có thể import sau ở trang Projects)</small></div>
        <DropZone files={files} error={fileError} disabled={busy || phase === 'done'}
          onPick={(p) => { if (p.length) { setFiles(p.slice(0, 1)); setFileError(checkDatasetFiles(p, format)) } }} />

        {phase === 'creating' && <div className="note n" role="status">Đang tạo project…</div>}
        {phase === 'uploading' && <RequestProgress request={null} uploadPercent={upload} />}
        {(phase === 'processing' || phase === 'done' || phase === 'failed') && <RequestProgress request={request} />}
        {phase === 'failed' && request?.report && <ValidationReport report={request.report} />}
        {phase === 'failed' && project && (
          <p className="hint">Project “{project.name}” đã được tạo; sửa tệp rồi bấm “Import lại”, hoặc đóng và import sau từ trang Projects.</p>
        )}
        {error && <div className="note r" role="alert">{error}</div>}

        <div className="form-foot">
          <div className="form-msg">
            {phase === 'done' && (
              <span className="ok-text" role="status">Created successfully, turn back projects page</span>
            )}
          </div>
          <div className="actions">
            {phase === 'done' ? (
              <button type="button" className="btn primary" onClick={onClose}>Back to Projects</button>
            ) : (
              <>
                <button type="button" className="btn" onClick={onClose} disabled={phase === 'creating'}>
                  {phase === 'uploading' || phase === 'processing' ? 'Chạy nền' : 'Cancel'}
                </button>
                <button className="btn primary" disabled={busy}>{project ? 'Import lại' : 'Submit & Continue'}</button>
              </>
            )}
          </div>
        </div>
      </form>

      {pickingRow && (
        <ColorPicker
          value={pickingRow.color}
          onCancel={() => setPicking(null)}
          onOk={(hex) => { editRow(pickingRow.key, { color: hex }); setPicking(null) }}
        />
      )}
    </Modal>
  )
}
