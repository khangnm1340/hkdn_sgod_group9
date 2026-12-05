import { useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'

type RGB = [number, number, number]
type HSV = [number, number, number] // h 0-360, s 0-1, v 0-1

export const SWATCHES = [
  '#22d3ee', '#f43f5e', '#2dd4bf', '#ec4899', '#fb923c', '#a3e635', '#16a34a', '#c026d3',
  '#4ade80', '#38bdf8', '#fbbf24', '#84cc16', '#facc15', '#64748b', '#a78bfa', '#ff7849',
  '#e879f9', '#3b82f6', '#b45309', '#be185d', '#ca8a04', '#99f6e4', '#d946ef', '#22c55e',
  '#f472b6', '#fb7185', '#ef4444', '#f59e0b', '#4f46e5', '#7e22ce',
]

const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n))

export function hexToRgb(hex: string): RGB | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim())
  if (!m) return null
  return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) as RGB
}

export const rgbToHex = (c: RGB) => `#${c.map((v) => clamp(Math.round(v), 0, 255).toString(16).padStart(2, '0')).join('')}`

function hsvToRgb([h, s, v]: HSV): RGB {
  const f = (n: number) => {
    const k = (n + h / 60) % 6
    return Math.round(255 * (v - v * s * Math.max(0, Math.min(k, 4 - k, 1))))
  }
  return [f(5), f(3), f(1)]
}

function rgbToHsv([r, g, b]: RGB): HSV {
  const [R, G, B] = [r / 255, g / 255, b / 255]
  const max = Math.max(R, G, B)
  const d = max - Math.min(R, G, B)
  let h = 0
  if (d) {
    h = max === R ? ((G - B) / d) % 6 : max === G ? (B - R) / d + 2 : (R - G) / d + 4
    h *= 60
    if (h < 0) h += 360
  }
  return [h, max ? d / max : 0, max]
}

interface Props {
  value: string
  onOk: (hex: string) => void
  onCancel: () => void
}

/** "Select color" popup (Figma: Color Picker Popup). */
export default function ColorPicker({ value, onOk, onCancel }: Props) {
  const initial = hexToRgb(value) ?? [156, 163, 175]
  const [hsv, setHsv] = useState<HSV>(() => rgbToHsv(initial))
  const [hexText, setHexText] = useState(rgbToHex(initial).slice(1).toUpperCase())
  const area = useRef<HTMLDivElement>(null)
  const dragging = useRef(false)
  const rgb = hsvToRgb(hsv)
  const hex = rgbToHex(rgb)

  useEffect(() => setHexText(hex.slice(1).toUpperCase()), [hex])

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        onCancel()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [onCancel])

  function pickAt(e: PointerEvent<HTMLDivElement>) {
    const r = e.currentTarget.getBoundingClientRect()
    setHsv([hsv[0], clamp((e.clientX - r.left) / r.width, 0, 1), 1 - clamp((e.clientY - r.top) / r.height, 0, 1)])
  }

  function onAreaKey(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.shiftKey ? 0.1 : 0.02
    const moves: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }
    const m = moves[e.key]
    if (!m) return
    e.preventDefault()
    setHsv([hsv[0], clamp(hsv[1] + m[0], 0, 1), clamp(hsv[2] + m[1], 0, 1)])
  }

  const setRgb = (c: RGB) => setHsv(rgbToHsv(c))

  return (
    <div className="cp-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onCancel() }}>
      <div className="cp" role="dialog" aria-modal="true" aria-label="Select color">
        <div className="cp-head">
          <b>Select color</b>
          <button type="button" className="cp-x" aria-label="Close" onClick={onCancel}>×</button>
        </div>
        <div
          ref={area} className="cp-area" role="slider" tabIndex={0}
          aria-label="Saturation and brightness" aria-valuetext={`${Math.round(hsv[1] * 100)}% saturation, ${Math.round(hsv[2] * 100)}% brightness`}
          style={{ background: `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, hsl(${hsv[0]} 100% 50%))` }}
          onPointerDown={(e) => { dragging.current = true; e.currentTarget.setPointerCapture(e.pointerId); pickAt(e) }}
          onPointerMove={(e) => { if (dragging.current) pickAt(e) }}
          onPointerUp={() => { dragging.current = false }}
          onKeyDown={onAreaKey}
        >
          <i className="cp-thumb" style={{ left: `${hsv[1] * 100}%`, top: `${(1 - hsv[2]) * 100}%` }} />
        </div>
        <div className="cp-hue-row">
          <input type="range" className="cp-hue" min={0} max={360} value={Math.round(hsv[0])} aria-label="Hue"
            onChange={(e) => setHsv([Number(e.target.value), hsv[1], hsv[2]])} />
          <i className="cp-preview" style={{ background: hex }} />
        </div>
        <div className="cp-fields">
          <label>
            <input value={hexText} maxLength={7} aria-label="Hex"
              onChange={(e) => {
                setHexText(e.target.value.toUpperCase())
                const c = hexToRgb(e.target.value)
                if (c) setRgb(c)
              }} />
            Hex
          </label>
          {(['R', 'G', 'B'] as const).map((ch, i) => (
            <label key={ch}>
              <input type="number" min={0} max={255} value={rgb[i]} aria-label={ch}
                onChange={(e) => {
                  const next = [...rgb] as RGB
                  next[i] = clamp(Number(e.target.value) || 0, 0, 255)
                  setRgb(next)
                }} />
              {ch}
            </label>
          ))}
        </div>
        <div className="cp-swatches">
          {SWATCHES.map((c) => (
            <button key={c} type="button" style={{ background: c }} aria-label={c} title={c}
              className={c === hex ? 'on' : ''} onClick={() => setRgb(hexToRgb(c)!)} />
          ))}
        </div>
        <div className="cp-actions">
          <button type="button" className="btn outline" onClick={() => setRgb(initial)}>Reset</button>
          <button type="button" className="btn outline" onClick={onCancel}>Cancel</button>
          <button type="button" className="btn blue" onClick={() => onOk(hex)}>Ok</button>
        </div>
      </div>
    </div>
  )
}
