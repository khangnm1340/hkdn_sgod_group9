import { useState } from 'react'
import { deleteProject } from '../api/client'
import type { Dataset } from '../api/types'
import Modal from './Modal'

/** Confirm, then DELETE /projects/{id}/ (owner only). Removes images, labels, jobs and exports. */
export default function DeleteProjectModal({ project, onClose, onDeleted }: {
  project: Dataset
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
      await deleteProject(project.id)
      onDeleted()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Xóa thất bại.')
      setBusy(false)
    }
  }

  return (
    <Modal title="Delete Project?" onClose={onClose} busy={busy} className="small">
      <p className="delete-text">
        Xóa vĩnh viễn project “{project.name}”: {project.image_count} ảnh, {project.annotation_count} annotations,
        các job và file export của project (trong PostgreSQL và thư mục storage). Không thể hoàn tác.
      </p>
      <label className="f">
        Gõ tên project để xác nhận
        <input type="text" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={project.name} autoFocus />
      </label>
      {error && <div className="note r" role="alert">{error}</div>}
      <div className="actions">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Cancel</button>
        <button type="button" className="btn danger" onClick={onDelete} disabled={busy || typed.trim() !== project.name.trim()}>
          {busy ? 'Đang xóa…' : 'Delete Project'}
        </button>
      </div>
    </Modal>
  )
}
