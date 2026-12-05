import { useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { JobStatus } from '../api/types'
import { JOB_STATUS, JOB_STATUS_ORDER } from './format'

interface Props {
  value: JobStatus
  onChange: (value: JobStatus) => void
  disabled?: boolean
  /** id of the visible "Status:" label */
  labelledBy?: string
}

/**
 * Status dropdown from the Figma (In Progress orange, Rejected red, Completed
 * green). A native <select> cannot colour its options, hence this listbox.
 */
export default function StatusSelect({ value, onChange, disabled, labelledBy }: Props) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(JOB_STATUS_ORDER.indexOf(value))
  const root = useRef<HTMLDivElement>(null)
  const listId = useId()

  useEffect(() => {
    if (!open) return
    const onDoc = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  function toggle() {
    setActive(JOB_STATUS_ORDER.indexOf(value))
    setOpen((o) => !o)
  }

  function pick(v: JobStatus) {
    setOpen(false)
    if (v !== value) onChange(v)
  }

  function onKey(e: KeyboardEvent<HTMLButtonElement>) {
    if (e.key === 'Escape') return setOpen(false)
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) return toggle()
      const step = e.key === 'ArrowDown' ? 1 : JOB_STATUS_ORDER.length - 1
      setActive((i) => (i + step) % JOB_STATUS_ORDER.length)
    }
    if ((e.key === 'Enter' || e.key === ' ') && open) {
      e.preventDefault()
      pick(JOB_STATUS_ORDER[active])
    }
  }

  return (
    <div className="ss" ref={root}>
      <button
        type="button" className="ss-btn" disabled={disabled}
        aria-haspopup="listbox" aria-expanded={open} aria-controls={listId} aria-labelledby={labelledBy}
        aria-activedescendant={open ? `${listId}-${JOB_STATUS_ORDER[active]}` : undefined}
        onClick={toggle} onKeyDown={onKey}
      >
        <span className={JOB_STATUS[value].cls}>{JOB_STATUS[value].label}</span>
        <span className="ss-caret" aria-hidden="true">▾</span>
      </button>
      {open && (
        <ul className="ss-list" role="listbox" id={listId} aria-labelledby={labelledBy}>
          {JOB_STATUS_ORDER.map((s, i) => (
            <li
              key={s} id={`${listId}-${s}`} role="option" aria-selected={s === value}
              className={`${JOB_STATUS[s].cls}${i === active ? ' active' : ''}`}
              onMouseDown={(e) => e.preventDefault()} onMouseEnter={() => setActive(i)} onClick={() => pick(s)}
            >
              {JOB_STATUS[s].label}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
