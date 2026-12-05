import { useEffect, useRef, useState } from 'react'
import { cancelRequest, downloadResult, exportDataset, waitForRequest } from '../api/client'
import type { Dataset, RequestInfo } from '../api/types'
import { slug } from './ExportModal'
import FormatSelect, { DEFAULT_FORMAT } from './FormatSelect'
import Modal from './Modal'
import RequestProgress from './RequestProgress'

type Phase = 'form' | 'starting' | 'processing' | 'finished' | 'failed'

const TREE: Record<string, (images: boolean) => string> = {
  'Label Space 1.0': (images) => `${images ? '├── images/\n│   └── <image-id>_<tên>.jpg …\n' : ''}└── annotations.json   (annotation-platform v1, có "labels")`,
  'COCO 1.0': (images) => `${images ? '├── images/\n│   └── <image-id>_<tên>.jpg …\n' : ''}└── annotations/\n    └── instances_default.json   (categories = labels)`,
  'CVAT 1.1': (images) => `${images ? '├── images/\n│   └── <image-id>_<tên>.jpg …\n' : ''}└── annotations.xml   (<box label xtl ytl xbr ybr>, transcription)`,
  'YOLO 1.1': (images) => `├── obj.names, obj.data, train.txt\n└── obj_train_data/\n    ${images ? '├── <image-id>_<tên>.jpg …\n    ' : ''}└── <image-id>_<tên>.txt   (class xc yc w h, 0..1; không có chữ OCR)`,
  'Pascal VOC 1.1': (images) => `├── labelmap.txt, ImageSets/Main/default.txt\n${images ? '├── JPEGImages/<image-id>_<tên>.jpg …\n' : ''}└── Annotations/<image-id>_<tên>.xml`,
  'ICDAR Localization 1.0': (images) => `${images ? '├── images/default/<image-id>_<tên>.jpg …\n' : ''}└── text_localization/default/\n    └── gt_<image-id>_<tên>.txt   (x1,y1,x2,y2,"chữ"; chỉ khung OCR)`,
  'WiderFace 1.0': (images) => `${images ? '├── WIDER_train/images/<image-id>_<tên>.jpg …\n' : ''}└── wider_face_split/\n    └── wider_face_train_bbx_gt.txt   (ảnh, số mặt, "x y w h …"; chỉ khung face)`,
}

/**
 * "Export dataset" like CVAT: format, Save images, custom name -> POST export
 * (202 rq_id) -> poll until finished -> download result_url.
 */
export interface ExportTarget {
  kind: 'project' | 'job'
  id: string
  /** Shown in the title, e.g. the project name or "Job #1 — Sgod". */
  title: string
  /** Base of the default file name. */
  fileBase: string
  imageCount: number
}

export const projectTarget = (p: Dataset): ExportTarget => ({
  kind: 'project', id: p.id, title: p.name, fileBase: p.name, imageCount: p.image_count,
})

export default function ExportDatasetModal({ target, onClose }: { target: ExportTarget; onClose: () => void }) {
  const [format, setFormat] = useState(DEFAULT_FORMAT)
  const [saveImages, setSaveImages] = useState(true)
  const [name, setName] = useState('')
  const [phase, setPhase] = useState<Phase>('form')
  const [request, setRequest] = useState<RequestInfo | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [reused, setReused] = useState(false)
  const abort = useRef<AbortController | null>(null)

  useEffect(() => () => abort.current?.abort(), [])

  const placeholder = `${slug(target.fileBase)}-${format.split(' ')[0].toLowerCase()}${saveImages ? '-images' : ''}`
  const fileName = `${(name.trim() ? slug(name.trim()) : placeholder).replace(/\.zip$/i, '')}.zip`
  const busy = phase === 'starting' || phase === 'processing'

  async function download(r: RequestInfo) {
    if (!r.result_url) return
    try {
      setSaved(await downloadResult(r.result_url, fileName))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Tải file thất bại.')
    }
  }

  async function onOk() {
    setError('')
    setSaved('')
    setReused(false)
    setRequest(null)
    setPhase('starting')
    try {
      const { rq_id, reused: again } = await exportDataset(target, format, saveImages, fileName)
      setReused(Boolean(again))
      setPhase('processing')
      abort.current = new AbortController()
      const done = await waitForRequest(rq_id, setRequest, abort.current.signal)
      setPhase(done.status === 'finished' ? 'finished' : 'failed')
      if (done.status === 'finished') await download(done)
    } catch (err) {
      if (abort.current?.signal.aborted) return
      setError(err instanceof Error ? err.message : 'Export thất bại.')
      setPhase('form')
    }
  }

  return (
    <Modal title={target.kind === 'job' ? `Export “${target.title}” as a dataset` : `Export project “${target.title}” as a dataset`} onClose={onClose}>
      <label className="f">
        Export format
        <FormatSelect kind="exporters" value={format} disabled={busy} onChange={(v) => { setFormat(v); setPhase('form') }} />
      </label>
      <label className="check">
        <input type="checkbox" checked={saveImages} disabled={busy}
          onChange={(e) => { setSaveImages(e.target.checked); setPhase('form') }} />
        Save images ({target.imageCount} ảnh)
      </label>
      <label className="f">
        Custom name
        <input type="text" value={name} placeholder={placeholder} maxLength={100} disabled={busy}
          onChange={(e) => setName(e.target.value)} />
      </label>
      <pre className="tree">{`${fileName}\n${TREE[format]?.(saveImages) ?? ''}`}</pre>

      {phase === 'starting' && <div className="note n" role="status">Đang tạo request export…</div>}
      {(phase === 'processing' || phase === 'finished' || phase === 'failed') && <RequestProgress request={request} />}
      {reused && <div className="note n" role="status">Project chưa thay đổi từ lần export trước: dùng lại file đã tạo, không cần export lại.</div>}
      {saved && <div className="note g" role="status">Đã tải xuống {saved}. Link tải giữ đến {request?.expiry_date ? new Date(request.expiry_date).toLocaleString('vi-VN') : '24 giờ'}.</div>}
      {error && <div className="note r" role="alert">{error}</div>}

      <div className="actions end">
        {phase === 'processing' && request?.cancellable && (
          <button type="button" className="btn" onClick={() => cancelRequest(request.id).catch((e) => setError(e.message))}>
            Hủy export
          </button>
        )}
        <button type="button" className="btn" onClick={onClose}>{busy ? 'Chạy nền' : 'Close'}</button>
        {phase === 'finished' && request?.result_url ? (
          <button type="button" className="btn primary" onClick={() => download(request)}>Download lại</button>
        ) : (
          <button type="button" className="btn primary" disabled={busy} onClick={onOk}>OK</button>
        )}
      </div>
    </Modal>
  )
}
