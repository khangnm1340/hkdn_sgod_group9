import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'

interface Props {
  title: string
  onClose: () => void
  /** While busy the dialog cannot be dismissed (upload / request in flight). */
  busy?: boolean
  /** Extra class on the dialog box, e.g. "small" or "wide". */
  className?: string
  children: ReactNode
}

export default function Modal({ title, onClose, busy = false, className = '', children }: Props) {
  const dialog = useRef<HTMLDivElement>(null)
  const latest = useRef({ onClose, busy })
  latest.current = { onClose, busy }

  useEffect(() => {
    dialog.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !latest.current.busy) latest.current.onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  return (
    <div
      className="backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !busy) onClose()
      }}
    >
      <div className={`modal ${className}`.trim()} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={dialog}>
        <h2 className="modal-title">{title}</h2>
        {children}
      </div>
    </div>
  )
}
