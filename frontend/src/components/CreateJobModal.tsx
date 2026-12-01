import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { createJob, getMe, listUsers } from '../api/client'
import type { Dataset, Job, JobStage, JobStatus } from '../api/types'
import { formatDateTime } from './format'
import Modal from './Modal'
import StatusSelect from './StatusSelect'

const MAX_QUANTITY = 100

interface Props {
  /** Projects the current user owns (only owners create jobs). */
  datasets: Dataset[]
  initialDatasetId?: string
  onClose: () => void
  onCreated: (job: Job) => void
}

/**
 * "Create New Job" (Figma): Job #n, Created/Updated, Select User, Stage,
 * Status, Quantity (1-100, never more than the project's unassigned images).
 * The server assigns the oldest unassigned images, so jobs never overlap.
 */
export default function CreateJobModal({ datasets, initialDatasetId, onClose, onCreated }: Props) {
  const me = useQuery({ queryKey: ['me'], queryFn: getMe })
  const users = useQuery({ queryKey: ['users'], queryFn: listUsers })
  const [datasetId, setDatasetId] = useState(
    datasets.some((d) => d.id === initialDatasetId) ? initialDatasetId! : (datasets[0]?.id ?? ''),
  )
  const [assignee, setAssignee] = useState<number | ''>('')
  const [stage, setStage] = useState<JobStage>('worker')
  const [status, setStatus] = useState<JobStatus>('in_progress')
  const [quantity, setQuantity] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [created, setCreated] = useState<Job | null>(null)
  const [openedAt] = useState(() => new Date())

  const dataset = datasets.find((d) => d.id === datasetId)
  // Opened from a project's Jobs page (or only one project): no project picker, like the Figma.
  const fixedProject = datasets.length === 1 || datasets.some((d) => d.id === initialDatasetId)
  const cap = Math.min(MAX_QUANTITY, dataset?.unassigned_count ?? 0)

  // Defaults: the signed-in user, and 20 images (or fewer if fewer are left).
  useEffect(() => {
    if (assignee === '' && me.data) setAssignee(Number(me.data.id))
  }, [me.data, assignee])
  useEffect(() => {
    setQuantity(cap ? String(Math.min(20, cap)) : '')
    setError('')
  }, [datasetId, cap])

  const userOptions = useMemo(() => users.data ?? [], [users.data])

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!dataset) return setError('Chọn project.')
    if (assignee === '') return setError('Chọn người được giao (Select User).')
    const q = Number(quantity)
    if (!Number.isInteger(q) || q < 1 || q > cap) {
      return setError(cap
        ? `Quantity phải là số nguyên từ 1 đến ${cap} (tối đa 100 và không vượt số ảnh chưa giao).`
        : 'Project này không còn ảnh chưa giao job.')
    }
    setBusy(true)
    setError('')
    try {
      const job = await createJob({ dataset: dataset.id, assignee, stage, status, quantity: q })
      setCreated(job)
      onCreated(job)
      setTimeout(onClose, 900)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Tạo job thất bại.')
    } finally {
      setBusy(false)
    }
  }

  const locked = busy || created !== null
  const stamp = created ? { c: created.created_at, u: created.updated_at } : { c: openedAt, u: openedAt }

  return (
    <Modal title="Create New Job" onClose={onClose} busy={busy} className="wide job-modal">
      <form onSubmit={onSubmit} noValidate>
        <div className="row job-modal-head">
          <h3 className="job-no-big">Job #{created ? created.seq : (dataset?.job_seq ?? 0) + 1}</h3>
          {fixedProject ? (
            <span className="hint">{dataset?.name}</span>
          ) : (
            <label className="inline-field">
              <span>Project</span>
              <select value={datasetId} disabled={locked} onChange={(e) => setDatasetId(e.target.value)}>
                {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            </label>
          )}
        </div>
        <div className="info-box">
          Created:&nbsp; {formatDateTime(stamp.c)}<br />
          Updated:&nbsp; {formatDateTime(stamp.u)}
        </div>

        <div className="job-grid">
          <label className="f">
            Select User:
            <select value={assignee} disabled={locked || users.isPending}
              onChange={(e) => setAssignee(e.target.value === '' ? '' : Number(e.target.value))}>
              {assignee === '' && <option value="">{users.isPending ? 'Đang tải…' : 'Chọn user'}</option>}
              {userOptions.map((u) => <option key={u.id} value={u.id} title={u.email}>{u.name}</option>)}
            </select>
          </label>
          <label className="f">
            Stage:
            <select value={stage} disabled={locked} onChange={(e) => setStage(e.target.value as JobStage)}>
              <option value="worker">Worker</option>
              <option value="reviewer">Reviewer</option>
            </select>
          </label>
          <div className="f">
            <span id="cj-status">Status:</span>
            <StatusSelect value={status} onChange={setStatus} disabled={locked} labelledBy="cj-status" />
          </div>
          <label className="f">
            Quantity: <span className="req">*</span>
            <input type="number" min={1} max={cap || 1} step={1} inputMode="numeric" value={quantity}
              disabled={locked || cap === 0} onChange={(e) => setQuantity(e.target.value)} />
          </label>
        </div>
        <p className="hint">
          {dataset
            ? dataset.unassigned_count
              ? `Còn ${dataset.unassigned_count} ảnh chưa giao job. Mỗi job tối đa ${MAX_QUANTITY} ảnh.`
              : 'Project này không còn ảnh chưa giao job.'
            : ''}
        </p>

        <div className="form-foot">
          <div className="form-msg">
            {created && <span className="ok-text" role="status">Created successfully</span>}
            {error && <span className="err-text" role="alert">{error}</span>}
          </div>
          <div className="actions">
            <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
            <button className="btn primary" disabled={locked || cap === 0}>{busy ? 'Đang tạo…' : 'Submit'}</button>
          </div>
        </div>
      </form>
    </Modal>
  )
}
