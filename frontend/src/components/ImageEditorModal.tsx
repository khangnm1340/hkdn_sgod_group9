import { useCallback, useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import * as THREE from 'three'
import { useQuery } from '@tanstack/react-query'
import { ApiError, fetchImageUrl, getImageAnnotations, reviewImage, saveImageAnnotations } from '../api/client'
import type { AnnotationKind, EditorAnnotation } from '../api/types'
import { REVIEW_STATUS } from './format'
import Modal from './Modal'

const COLOR: Record<AnnotationKind, string> = { ocr: '#d97706', face: '#2563eb' }
const MIN_BOX = 4 // drags shorter than this (screen px) count as a click
const MAX_ZOOM = 20
const BG = 0x111827

/** Camera state in image pixels: centre (cx, cy) and zoom = screen px per image px. */
type View = { cx: number; cy: number; zoom: number }
type Pt = { x: number; y: number }
type Drag =
  | { mode: 'draw'; a: Pt; b: Pt; sa: Pt }
  | { mode: 'pan'; sx: number; sy: number; view: View }

interface Props {
  imageId: string
  imageName: string
  onClose: () => void
  /** Called after a successful save or review so lists can refresh. */
  onChanged: () => void
}

/** Dispose every child of a group (geometry + material) and remove it. */
function clearGroup(group: THREE.Group) {
  for (const child of [...group.children]) {
    group.remove(child)
    const obj = child as THREE.Mesh
    obj.geometry?.dispose()
    const mat = obj.material
    if (Array.isArray(mat)) mat.forEach((m) => m.dispose())
    else mat?.dispose()
  }
}

/** Rectangle outline in world space; image y grows downwards, world y upwards. */
function outline(x: number, y: number, w: number, h: number, color: string, z: number, dashed = 0) {
  const pts = [
    new THREE.Vector3(x, -y, z), new THREE.Vector3(x + w, -y, z),
    new THREE.Vector3(x + w, -(y + h), z), new THREE.Vector3(x, -(y + h), z),
  ]
  const geometry = new THREE.BufferGeometry().setFromPoints(pts)
  if (dashed > 0) {
    const line = new THREE.LineLoop(geometry, new THREE.LineDashedMaterial({ color, dashSize: dashed, gapSize: dashed * 0.66 }))
    line.computeLineDistances()
    return line
  }
  return new THREE.LineLoop(geometry, new THREE.LineBasicMaterial({ color }))
}

/**
 * Bounding-box editor rendered with Three.js (WebGL). The image is a textured
 * plane in an orthographic scene whose units are image pixels.
 *
 * Left drag draws a box, a click selects one, Delete removes it; right or
 * middle drag pans, the wheel zooms around the cursor. "Save" replaces all
 * boxes of the image on the server (validated with the same rules as
 * import). Owners, dataset reviewers and reviewer-stage assignees can
 * Approve / Reject.
 */
export default function ImageEditorModal({ imageId, imageName, onClose, onChanged }: Props) {
  const q = useQuery({ queryKey: ['image-annotations', imageId], queryFn: () => getImageAnnotations(imageId) })
  const [boxes, setBoxes] = useState<EditorAnnotation[]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const [kind, setKind] = useState<AnnotationKind>('ocr')
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [errors, setErrors] = useState<{ location: string; message: string }[]>([])
  const [img, setImg] = useState<HTMLImageElement | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  const [view, setView] = useState<View | null>(null)
  const [drag, setDrag] = useState<Drag | null>(null)

  const wrap = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const gl = useRef<{
    renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.OrthographicCamera
    boxes: THREE.Group; texture: THREE.Texture; plane: THREE.Mesh
  } | null>(null)
  const viewRef = useRef<View | null>(null)
  viewRef.current = view

  const info = q.data?.image
  const canEdit = !!info?.can_edit
  const W = info?.width ?? 1
  const H = info?.height ?? 1

  // Server data -> local editable copy (only when not editing).
  useEffect(() => {
    if (q.data && !dirty) setBoxes(q.data.annotations.map((a) => ({ ...a })))
  }, [q.data, dirty])

  // Load the protected image once (fetched with the Bearer token).
  useEffect(() => {
    const ctrl = new AbortController()
    let url: string | null = null
    fetchImageUrl(imageId, ctrl.signal)
      .then((u) => {
        if (ctrl.signal.aborted) return URL.revokeObjectURL(u)
        url = u
        const el = new Image()
        el.onload = () => setImg(el)
        el.src = u
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setMessage({ ok: false, text: 'Không tải được ảnh.' })
      })
    return () => {
      ctrl.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [imageId])

  const fitView = useCallback((w: number, h: number): View => ({
    cx: W / 2, cy: H / 2, zoom: Math.min(w / W, h / H) * 0.96,
  }), [W, H])

  // Canvas size follows its container; height keeps the image's aspect within limits.
  useEffect(() => {
    const el = wrap.current
    if (!el || !info) return
    const measure = () => {
      const w = el.clientWidth
      const h = Math.round(Math.min(Math.max(w * (H / W), 260), window.innerHeight * 0.62))
      setSize((s) => (s.w === w && s.h === h ? s : { w, h }))
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [info, W, H])

  useEffect(() => {
    if (size.w && !viewRef.current) setView(fitView(size.w, size.h))
  }, [size, fitView])

  // Build the WebGL scene once the image is loaded (not again on every refetch).
  const hasInfo = !!info
  useEffect(() => {
    const cv = canvas.current
    if (!cv || !img || !hasInfo) return
    const renderer = new THREE.WebGLRenderer({ canvas: cv, antialias: true })
    renderer.setPixelRatio(window.devicePixelRatio)
    renderer.setClearColor(BG)
    const scene = new THREE.Scene()
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 100)
    camera.position.z = 10
    const texture = new THREE.Texture(img)
    texture.colorSpace = THREE.SRGBColorSpace
    texture.minFilter = THREE.LinearFilter
    texture.generateMipmaps = false
    texture.needsUpdate = true
    const plane = new THREE.Mesh(new THREE.PlaneGeometry(W, H), new THREE.MeshBasicMaterial({ map: texture }))
    plane.position.set(W / 2, -H / 2, 0)
    const group = new THREE.Group()
    scene.add(plane, group)
    gl.current = { renderer, scene, camera, boxes: group, texture, plane }
    return () => {
      clearGroup(group)
      plane.geometry.dispose()
      ;(plane.material as THREE.Material).dispose()
      texture.dispose()
      renderer.dispose()
      gl.current = null
    }
  }, [img, hasInfo, W, H])

  // Redraw on any change (render on demand, no animation loop).
  useEffect(() => {
    const g = gl.current
    if (!g || !view || !size.w) return
    g.renderer.setSize(size.w, size.h, false)
    const hw = size.w / (2 * view.zoom)
    const hh = size.h / (2 * view.zoom)
    Object.assign(g.camera, { left: -hw, right: hw, top: hh, bottom: -hh })
    g.camera.position.set(view.cx, -view.cy, 10)
    g.camera.updateProjectionMatrix()

    clearGroup(g.boxes)
    const px = 1 / view.zoom // one screen pixel, in image pixels
    boxes.forEach((b, i) => {
      const [x, y, w, h] = b.bbox
      g.boxes.add(outline(x, y, w, h, COLOR[b.kind], 1))
      if (i === selected) {
        g.boxes.add(outline(x - px, y - px, w + 2 * px, h + 2 * px, COLOR[b.kind], 1))
        const fill = new THREE.Mesh(
          new THREE.PlaneGeometry(w, h),
          new THREE.MeshBasicMaterial({ color: COLOR[b.kind], transparent: true, opacity: 0.18 }),
        )
        fill.position.set(x + w / 2, -(y + h / 2), 0.5)
        g.boxes.add(fill)
      }
    })
    if (drag?.mode === 'draw') {
      const x = Math.min(drag.a.x, drag.b.x)
      const y = Math.min(drag.a.y, drag.b.y)
      g.boxes.add(outline(x, y, Math.abs(drag.b.x - drag.a.x), Math.abs(drag.b.y - drag.a.y), COLOR[kind], 2, 6 * px))
    }
    g.renderer.render(g.scene, g.camera)
  }, [boxes, selected, drag, view, size, kind, img])

  // Wheel zoom around the cursor (needs a non-passive listener to stop page scroll).
  useEffect(() => {
    const cv = canvas.current
    if (!cv) return
    const onWheel = (e: WheelEvent) => {
      const v = viewRef.current
      if (!v) return
      e.preventDefault()
      const r = cv.getBoundingClientRect()
      const sx = e.clientX - r.left
      const sy = e.clientY - r.top
      const ix = v.cx + (sx - r.width / 2) / v.zoom
      const iy = v.cy + (sy - r.height / 2) / v.zoom
      const minZoom = Math.min(r.width / W, r.height / H) * 0.25
      const zoom = Math.min(MAX_ZOOM, Math.max(minZoom, v.zoom * Math.exp(-e.deltaY * 0.0015)))
      setView({ zoom, cx: ix - (sx - r.width / 2) / zoom, cy: iy - (sy - r.height / 2) / zoom })
    }
    cv.addEventListener('wheel', onWheel, { passive: false })
    return () => cv.removeEventListener('wheel', onWheel)
  }, [W, H, img])

  function screen(e: PointerEvent<HTMLCanvasElement>): Pt {
    const r = e.currentTarget.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }

  /** Screen point -> image pixel, clamped to the image. */
  function toImage(s: Pt): Pt {
    const v = view!
    const clamp = (n: number, max: number) => Math.min(max, Math.max(0, n))
    return {
      x: clamp(v.cx + (s.x - size.w / 2) / v.zoom, W),
      y: clamp(v.cy + (s.y - size.h / 2) / v.zoom, H),
    }
  }

  function edit(next: EditorAnnotation[]) {
    setBoxes(next)
    setDirty(true)
    setMessage(null)
    setErrors([])
  }

  function onDown(e: PointerEvent<HTMLCanvasElement>) {
    if (!view || busy) return
    e.currentTarget.setPointerCapture(e.pointerId)
    const s = screen(e)
    if (e.button === 0 && canEdit) {
      const p = toImage(s)
      setDrag({ mode: 'draw', a: p, b: p, sa: s })
    } else {
      setDrag({ mode: 'pan', sx: s.x, sy: s.y, view })
    }
  }

  function onMove(e: PointerEvent<HTMLCanvasElement>) {
    if (!drag) return
    const s = screen(e)
    if (drag.mode === 'draw') setDrag({ ...drag, b: toImage(s) })
    else setView({ ...drag.view, cx: drag.view.cx - (s.x - drag.sx) / drag.view.zoom, cy: drag.view.cy - (s.y - drag.sy) / drag.view.zoom })
  }

  function onUp(e: PointerEvent<HTMLCanvasElement>) {
    if (!drag) return
    const d = drag
    setDrag(null)
    if (d.mode !== 'draw') return
    const s = screen(e)
    const b = toImage(s)
    if (Math.abs(s.x - d.sa.x) < MIN_BOX || Math.abs(s.y - d.sa.y) < MIN_BOX) {
      // a click: select the smallest box under the pointer
      const hit = boxes
        .map((bx, i) => ({ i, bb: bx.bbox }))
        .filter(({ bb }) => b.x >= bb[0] && b.x <= bb[0] + bb[2] && b.y >= bb[1] && b.y <= bb[1] + bb[3])
        .sort((p, q2) => p.bb[2] * p.bb[3] - q2.bb[2] * q2.bb[3])[0]
      setSelected(hit ? hit.i : null)
      return
    }
    const r3 = (v: number) => Math.round(v * 1000) / 1000
    const box: EditorAnnotation = {
      kind,
      bbox: [r3(Math.min(d.a.x, b.x)), r3(Math.min(d.a.y, b.y)), r3(Math.abs(b.x - d.a.x)), r3(Math.abs(b.y - d.a.y))],
      ...(kind === 'ocr' ? { transcription: '' } : {}),
    }
    edit([...boxes, box])
    setSelected(boxes.length)
  }

  function remove(i: number) {
    edit(boxes.filter((_, j) => j !== i))
    setSelected(null)
  }

  function onCanvasKey(e: KeyboardEvent<HTMLCanvasElement>) {
    if ((e.key === 'Delete' || e.key === 'Backspace') && selected !== null && canEdit) {
      e.preventDefault()
      remove(selected)
    }
  }

  function zoomBy(factor: number) {
    if (!view) return
    const minZoom = Math.min(size.w / W, size.h / H) * 0.25
    setView({ ...view, zoom: Math.min(MAX_ZOOM, Math.max(minZoom, view.zoom * factor)) })
  }

  async function onSave() {
    setBusy(true)
    setMessage(null)
    setErrors([])
    try {
      const res = await saveImageAnnotations(imageId, boxes)
      setBoxes(res.annotations.map((a) => ({ ...a })))
      setDirty(false)
      await q.refetch()
      setMessage({ ok: true, text: `Đã lưu ${res.annotations.length} nhãn. Ảnh chuyển sang ${REVIEW_STATUS[res.image.review_status].label}.` })
      onChanged()
    } catch (err) {
      if (err instanceof ApiError && err.details.length) setErrors(err.details)
      setMessage({ ok: false, text: err instanceof Error ? err.message : 'Lưu thất bại.' })
    } finally {
      setBusy(false)
    }
  }

  async function onReview(decision: 'approved' | 'rejected') {
    setBusy(true)
    setMessage(null)
    try {
      const res = await reviewImage(imageId, decision)
      await q.refetch()
      const jobDone = res.job_status === 'completed' ? ' Job đã hoàn thành.' : ''
      setMessage({ ok: true, text: `Đã ${decision === 'approved' ? 'duyệt (Approved)' : 'từ chối (Rejected)'} ảnh.${jobDone}` })
      onChanged()
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : 'Thao tác thất bại.' })
    } finally {
      setBusy(false)
    }
  }

  function close() {
    if (dirty && !window.confirm('Có thay đổi chưa lưu. Đóng editor và bỏ các thay đổi?')) return
    onClose()
  }

  const status = info ? REVIEW_STATUS[info.review_status] : null
  const boxLabel = (loc: string) => loc.replace(/^annotations\.json #/, 'Nhãn #')
  const toScreen = (x: number, y: number) =>
    view ? { left: (x - view.cx) * view.zoom + size.w / 2, top: (y - view.cy) * view.zoom + size.h / 2 } : { left: 0, top: 0 }

  return (
    <Modal title={`Editor — ${imageName}`} onClose={close} busy={busy} className="editor-modal">
      {q.isPending && <p className="hint">Đang tải…</p>}
      {q.isError && <div className="note r" role="alert">{q.error.message}</div>}
      {info && (
        <div className="editor">
          <div className="editor-stage">
            <div className="viewer-tools">
              <button type="button" className="btn" onClick={() => setView(fitView(size.w, size.h))}>Vừa khung</button>
              <button type="button" className="btn" onClick={() => zoomBy(1.25)} aria-label="Phóng to">+</button>
              <button type="button" className="btn" onClick={() => zoomBy(0.8)} aria-label="Thu nhỏ">−</button>
              <span className="hint">{view ? `${Math.round(view.zoom * 100)}%` : ''}</span>
            </div>
            <div className="viewer" ref={wrap} style={{ height: size.h || undefined }}>
              <canvas
                ref={canvas}
                className={canEdit ? 'drawable' : ''}
                style={{ width: size.w, height: size.h }}
                tabIndex={0}
                aria-label={`Ảnh ${imageName}. ${canEdit ? 'Kéo chuột trái để vẽ bbox, bấm vào bbox để chọn, phím Delete để xóa.' : 'Chỉ xem.'} Chuột phải hoặc giữa để kéo ảnh, lăn chuột để phóng to.`}
                onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp} onKeyDown={onCanvasKey}
                onContextMenu={(e) => e.preventDefault()}
              />
              {view && boxes.map((b, i) => {
                const p = toScreen(b.bbox[0], b.bbox[1])
                return (
                  <span key={b.id ?? `tag-${i}`} className="box-tag" aria-hidden="true"
                    style={{ left: p.left, top: Math.max(0, p.top - 18), background: COLOR[b.kind] }}>
                    {i + 1} {b.kind === 'ocr' ? 'OCR' : 'Face'}{b.kind === 'ocr' && b.transcription ? `: ${b.transcription}` : ''}
                  </span>
                )
              })}
              {!img && <div className="viewer-loading">Đang tải ảnh…</div>}
            </div>
            <p className="hint">
              {info.width} × {info.height} px · Trạng thái: <span className={status?.cls}>● {status?.label}</span>
              {!canEdit && ' · Bạn chỉ có quyền xem ảnh này.'}
            </p>
          </div>

          <aside className="editor-side">
            {canEdit && (
              <fieldset className="kind-pick">
                <legend className="f">Label cho bbox mới</legend>
                <label className="check"><input type="radio" name="kind" checked={kind === 'ocr'} onChange={() => setKind('ocr')} /> <i className="dot" style={{ background: COLOR.ocr }} /> OCR (có transcription)</label>
                <label className="check"><input type="radio" name="kind" checked={kind === 'face'} onChange={() => setKind('face')} /> <i className="dot" style={{ background: COLOR.face }} /> Face</label>
              </fieldset>
            )}
            <h3>Nhãn ({boxes.length})</h3>
            {boxes.length === 0 && <p className="hint">Chưa có nhãn. {canEdit ? 'Kéo chuột trên ảnh để vẽ.' : ''}</p>}
            <ol className="box-list">
              {boxes.map((b, i) => (
                <li key={b.id ?? `new-${i}`} className={i === selected ? 'sel' : ''}>
                  <div className="row">
                    <button type="button" className="link" onClick={() => setSelected(i)}>
                      <i className="dot" style={{ background: COLOR[b.kind] }} /> #{i + 1} {b.kind === 'ocr' ? 'OCR' : 'Face'}
                    </button>
                    {canEdit && <button type="button" className="link danger" onClick={() => remove(i)} aria-label={`Xóa nhãn #${i + 1}`}>Xóa</button>}
                  </div>
                  <code>[{b.bbox.map((v) => Math.round(v)).join(', ')}]</code>
                  {b.kind === 'ocr' && (
                    <input
                      type="text" placeholder="Transcription" aria-label={`Transcription nhãn #${i + 1}`}
                      value={b.transcription ?? ''} disabled={!canEdit || busy}
                      onChange={(e) => edit(boxes.map((x, j) => (j === i ? { ...x, transcription: e.target.value } : x)))}
                    />
                  )}
                </li>
              ))}
            </ol>
          </aside>
        </div>
      )}

      {errors.length > 0 && (
        <ul className="errlist">
          {errors.map((er, i) => <li key={i}>• [{boxLabel(er.location)}] {er.message}</li>)}
        </ul>
      )}
      {message && <div className={`note ${message.ok ? 'g' : 'r'}`} role={message.ok ? 'status' : 'alert'}>{message.text}</div>}

      <div className="actions end">
        <button type="button" className="btn" onClick={close} disabled={busy}>Close</button>
        {info?.can_review && (
          <>
            <button type="button" className="btn" onClick={() => onReview('rejected')} disabled={busy || dirty}
              title={dirty ? 'Lưu thay đổi trước khi duyệt' : undefined}>Reject</button>
            <button type="button" className="btn" onClick={() => onReview('approved')} disabled={busy || dirty}
              title={dirty ? 'Lưu thay đổi trước khi duyệt' : undefined}>Approve</button>
          </>
        )}
        {canEdit && <button type="button" className="btn primary" onClick={onSave} disabled={busy || !dirty}>{busy ? 'Đang lưu…' : 'Save'}</button>}
      </div>
    </Modal>
  )
}
