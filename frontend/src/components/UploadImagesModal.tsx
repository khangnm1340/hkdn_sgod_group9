import { useState } from 'react'
import { uploadTaskImages } from '../api/client'
import type { Dataset, TaskImage } from '../api/types'
import Modal from './Modal'

const IMAGE = /\.(jpe?g|png)$/i

/**
 * "Upload images": add local JPG/PNG files to a task (POST /tasks/{id}/images/).
 * The images join the task like imported ones (unassigned, no annotations yet).
 * Nothing is stored unless every file is a valid image.
 */
export default function UploadImagesModal({ task, onClose, onDone }: {
  task: Dataset; onClose: () => void; onDone: () => void
}) {
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [done, setDone] = useState<TaskImage[] | null>(null)

  function pick(list: FileList | null) {
    const picked = Array.from(list ?? [])
    const wrong = picked.filter((f) => !IMAGE.test(f.name))
    setError(wrong.length ? `Chỉ nhận ảnh JPG/PNG: ${wrong.map((f) => f.name).join(', ')}` : '')
    setFiles(picked.filter((f) => IMAGE.test(f.name)))
    setDone(null)
  }

  async function onOk() {
    if (!files.length) return setError('Chọn ít nhất 1 ảnh.')
    setBusy(true)
    setError('')
    try {
      const res = await uploadTaskImages(task.id, files)
      setDone(res.images)
      setFiles([])
      onDone()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Tải ảnh lên thất bại.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={`Upload images to task “${task.name}”`} onClose={onClose} busy={busy}>
      <label className="f">
        Ảnh (JPG/PNG, chọn được nhiều ảnh)
        <input type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" multiple disabled={busy}
          onChange={(e) => pick(e.target.files)} />
      </label>
      {files.length > 0 && <p className="hint">Đã chọn {files.length} ảnh.</p>}
      {error && <div className="note r" role="alert">{error}</div>}
      {done && <div className="note g" role="status">Đã thêm {done.length} ảnh vào task.</div>}
      <div className="actions end">
        <button type="button" className="btn" onClick={onClose} disabled={busy}>Close</button>
        <button type="button" className="btn primary" onClick={onOk} disabled={busy || !files.length}>
          {busy ? 'Đang tải lên…' : 'Upload'}
        </button>
      </div>
    </Modal>
  )
}
