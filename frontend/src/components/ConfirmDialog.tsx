import { useEffect, useState } from 'react'
import { Trash2 } from 'lucide-react'

interface Props {
  title: string
  description: React.ReactNode
  confirmLabel?: string
  cancelLabel?: string
  busyLabel?: string
  onClose: () => void
  onConfirm: () => void | Promise<void>
}

export function ConfirmDialog({ title, description, confirmLabel = 'Delete', cancelLabel = 'Cancel', busyLabel = 'Deleting…', onClose, onConfirm }: Props) {
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape' && !busy) onClose() }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [busy, onClose])
  async function run() {
    setBusy(true)
    try { await onConfirm() } finally { setBusy(false) }
  }
  return (
    <div className="project-delete-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}>
      <div className="project-delete-dialog" role="alertdialog" aria-modal="true" aria-labelledby="br-confirm-title" aria-describedby="br-confirm-description">
        <div className="project-delete-icon" aria-hidden="true"><Trash2 size={22} /></div>
        <div className="project-delete-copy">
          <h2 id="br-confirm-title">{title}</h2>
          <p id="br-confirm-description">{description}</p>
        </div>
        <div className="project-delete-actions">
          <button type="button" onClick={onClose} disabled={busy}>{cancelLabel}</button>
          <button type="button" className="project-delete-confirm" onClick={() => void run()} disabled={busy}>{busy ? busyLabel : confirmLabel}</button>
        </div>
      </div>
    </div>
  )
}
