import { useEffect, useId, useRef } from 'react'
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
  className?: string
}

export function Modal({ open, title, subtitle, onClose, children, size = 'default', dismissOnBackdrop = true, labelledBy, className = '' }: Props) {
  const closeRef = useRef<HTMLButtonElement | null>(null)
  const dialogRef = useRef<HTMLDivElement | null>(null)
  const onCloseRef = useRef(onClose)
  const prevFocus = useRef<HTMLElement | null>(null)
  const uniqueId = useId()

  useEffect(() => { onCloseRef.current = onClose }, [onClose])

  useEffect(() => {
    if (!open) return
    prevFocus.current = document.activeElement as HTMLElement | null
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') { event.preventDefault(); onCloseRef.current() }
      if (event.key === 'Tab') {
        const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]') ?? []).filter((node) => node.getClientRects().length > 0)
        const first = items[0]
        const last = items.at(-1)
        if (event.shiftKey && (document.activeElement === first || !dialogRef.current?.contains(document.activeElement))) { event.preventDefault(); last?.focus() }
        else if (!event.shiftKey && (document.activeElement === last || !dialogRef.current?.contains(document.activeElement))) { event.preventDefault(); first?.focus() }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
      prevFocus.current?.focus?.()
    }
  }, [open])

  if (!open) return null

  const titleId = labelledBy ?? uniqueId

  return createPortal(
    <div className="br-modal-backdrop" onClick={() => dismissOnBackdrop && onClose()} role="presentation">
      <div
        ref={dialogRef}
        className={`br-modal ${size === 'wide' ? 'wide' : ''} ${className}`}
        role="dialog"
        aria-modal="true"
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
