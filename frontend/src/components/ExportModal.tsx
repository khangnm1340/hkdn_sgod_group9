import { useState } from 'react'
import { downloadExport } from '../api/client'
import type { Scope } from '../api/types'
import Modal from './Modal'

type Phase = 'idle' | 'preparing' | 'done' | 'error'

const mb = (bytes: number) => `${(bytes / (1024 * 1024)).toFixed(1)} MB`
/** File-name safe text; Vietnamese accents are dropped ("Văn bản hành chính" -> "van-ban-hanh-chinh"). */
export const slug = (t: string) =>
  t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D')
    .replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-+|-+$/g, '').toLowerCase() || 'dataset'

interface Props {
  scope: Scope
  /** Shown in the dialog title, e.g. the project name or "Job #1 — Street Sign OCR". */
  title: string
  /** Base of the suggested file name, e.g. "Street Sign OCR" or "Street Sign OCR-job-1". */
  fileBase: string
  imageCount: number
  annotationCount?: number
  sizeBytes?: number
  /** false = start on "annotations.json only" (CVAT-style "Export annotations"). */
  defaultIncludeImages?: boolean
  onClose: () => void
}

/**
 * "Export ZIP" / "Export annotations" for a project or a job.
 * Include images = ZIP with images/ + annotations.json; otherwise annotations.json only.
 */
export default function ExportModal(props: Props) {
  const { scope, title, fileBase, imageCount, annotationCount, sizeBytes, onClose } = props
  const [includeImages, setIncludeImages] = useState(props.defaultIncludeImages ?? true)
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')

  const fileName = includeImages ? `${slug(fileBase)}.zip` : `${slug(fileBase)}-annotations.json`

  async function onDownload() {
    setPhase('preparing')
    setMessage('')
    try {
      const saved = await downloadExport(scope, fileName, includeImages)
      setMessage(`Đóng gói hoàn tất! Trình duyệt đang tải xuống ${saved}.`)
      setPhase('done')
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Export thất bại.')
      setPhase('error')
    }
  }

  return (
    <Modal title={`Export “${title}”`} onClose={onClose} busy={phase === 'preparing'}>
      <p className="hint spaced">
        {includeImages
          ? `Gói xuất bao gồm ${imageCount} ảnh gốc (đặt tên kèm UUID tránh trùng lặp) và 1 tệp annotations.json chuẩn annotation-platform v1.`
          : `Chỉ xuất tệp annotations.json${annotationCount != null ? ` (${annotationCount} nhãn)` : ''}, không kèm ảnh. Có thể import lại bằng Import annotations.`}
      </p>
      <label className="check">
        <input type="checkbox" checked={includeImages} disabled={phase === 'preparing'}
          onChange={(e) => { setIncludeImages(e.target.checked); setPhase('idle') }} />
        Include images (Export ZIP)
      </label>
      <pre className="tree">{includeImages
        ? `${fileName}${sizeBytes != null ? `  (~${mb(sizeBytes)})` : ''}
├── images/
│   ├── <image-id>_image-001.jpg
│   └── …
└── annotations.json   (format: annotation-platform, version: 1)`
        : `${fileName}
(format: annotation-platform, version: 1)`}</pre>
      {phase === 'preparing' && <div className="note n" role="status">Đang lấy dữ liệu, chuẩn hóa JSON và đóng gói…</div>}
      {phase === 'done' && <div className="note g" role="status">{message}</div>}
      {phase === 'error' && <div className="note r" role="alert">{message}</div>}
      <div className="actions end">
        <button type="button" className="btn" onClick={onClose} disabled={phase === 'preparing'}>Close</button>
        <button type="button" className="btn primary" onClick={onDownload} disabled={phase === 'preparing'}>
          {includeImages ? 'Download ZIP' : 'Download JSON'}
        </button>
      </div>
    </Modal>
  )
}
