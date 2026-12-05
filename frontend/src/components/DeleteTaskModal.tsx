import { useState } from 'react'
import { deleteTask } from '../api/client'
import type { Dataset } from '../api/types'
import Modal from './Modal'

/** Confirm, then DELETE /tasks/{id}/ (owner only). Removes images, labels, jobs and exports. */
export default function DeleteTaskModal({ task, onClose, onDeleted }: {
  task: Dataset
  onClose: () => void
  onDeleted: () => void
}) {
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function onDelete() {
    setBusy(true)
    setError('')
    try {
      await deleteTask(task.id)
      onDeleted()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Xóa thất bại.')
      setBusy(false)
    }
  }

  return (
    <Modal title="Delete Task?" onClose={onClose} busy={busy} className="small">
      <p className="delete-text">
        Xóa vĩnh viễn task “{task.name}”: {task.image_count} ảnh, {task.annotation_count} annotations,
        các job và file export của task (trong PostgreSQL và thư mục storage). Không thể hoàn tác.
      </p>
      <label className="f">
        Gõ tên task để xác nhận
        <input type="text" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={task.name} autoFocus />
      </label>
      {error && <div className="note r" role="alert">{error}</div>}
      <div className="actions">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="button" className="btn danger" onClick={onDelete} disabled={busy || typed.trim() !== task.name.trim()}>
          {busy ? 'Đang xóa…' : 'Delete Task'}
        </button>
      </div>
    </Modal>
  )
}
