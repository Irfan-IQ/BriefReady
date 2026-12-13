import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { X } from 'lucide-react'

interface Props {
  open: boolean
  title: React.ReactNode
  subtitle?: React.ReactNode
  onClose: () => void
  children: React.ReactNode
  size?: 'default' | 'wide'
  dismissOnBackdrop?: boolean
  labelledBy?: string
  keepMounted?: boolean
}

export function Modal({ open, title, subtitle, onClose, children, size = 'default', dismissOnBackdrop = true, labelledBy, keepMounted = true }: Props) {
  const closeRef = useRef<HTMLButtonElement | null>(null)
  const prevFocus = useRef<HTMLElement | null>(null)
  const [hasOpened, setHasOpened] = useState(open)

  useEffect(() => { if (open) setHasOpened(true) }, [open])

  useEffect(() => {
    if (!open) return
    prevFocus.current = document.activeElement as HTMLElement | null
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); onClose() }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
      prevFocus.current?.focus?.()
    }
  }, [open, onClose])

  if (!open && (!keepMounted || !hasOpened)) return null

  const titleId = labelledBy ?? 'br-modal-title'
  const hidden = !open

  return createPortal(
    <div
      className={`br-modal-backdrop ${hidden ? 'hidden' : ''}`}
      onClick={() => !hidden && dismissOnBackdrop && onClose()}
      role="presentation"
      aria-hidden={hidden || undefined}
    >
      <div
        className={`br-modal ${size === 'wide' ? 'wide' : ''}`}
        role="dialog"
        aria-modal={hidden ? undefined : 'true'}
        aria-labelledby={titleId}
        onClick={(event) => event.stopPropagation()}
      >
        <header className="br-modal-head">
          <div className="br-modal-head-copy">
            <h2 id={titleId}>{title}</h2>
            {subtitle && <p className="br-modal-subtitle">{subtitle}</p>}
          </div>
          <button ref={closeRef} type="button" className="br-modal-close" aria-label="Close" onClick={onClose}><X size={18} /></button>
        </header>
        <div className="br-modal-body">{children}</div>
      </div>
    </div>,
    document.body,
  )
}
