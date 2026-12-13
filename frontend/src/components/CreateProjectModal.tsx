import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import type { ProjectCreate } from '../types/api'

export function CreateProjectModal({ onCreate, onClose }: { onCreate: (input: ProjectCreate) => Promise<void>; onClose: () => void }) {
  const [name, setName] = useState('')
  const [client, setClient] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [closing, setClosing] = useState(false)
  const [discard, setDiscard] = useState(false)
  const dialog = useRef<HTMLDivElement>(null)
  const first = useRef<HTMLInputElement>(null)
  const busyRef = useRef(false)
  const previousFocus = useRef(document.activeElement as HTMLElement | null)

  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    const trigger = previousFocus.current
    document.body.style.overflow = 'hidden'
    first.current?.focus()
    return () => { document.body.style.overflow = oldOverflow; trigger?.focus() }
  }, [])
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') { if (discard) setDiscard(false); else requestClose() }
      if (event.key !== 'Tab' || !dialog.current) return
      const scope = discard ? dialog.current.querySelector('.create-project-confirm') ?? dialog.current : dialog.current
      const controls = Array.from(scope.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)')).filter((item) => item.getClientRects().length)
      const current = controls.indexOf(document.activeElement as HTMLElement)
      if (event.shiftKey && current <= 0) { event.preventDefault(); controls.at(-1)?.focus() }
      else if (!event.shiftKey && current === controls.length - 1) { event.preventDefault(); controls[0]?.focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  })
  function close() { setClosing(true); window.setTimeout(onClose, 260) }
  function requestClose() { if (busyRef.current) return; if (name.trim() || client.trim()) setDiscard(true); else close() }
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim() || busyRef.current) return
    busyRef.current = true; setBusy(true); setError('')
    try { await onCreate({ name: name.trim(), client_name: client.trim() || null }); close() }
    catch (reason) { setError((reason as Error).message || 'Could not create the project.') }
    finally { busyRef.current = false; setBusy(false) }
  }

  return <div className={`create-project-backdrop ${closing ? 'is-closing' : ''}`} onMouseDown={(event) => { if (event.target === event.currentTarget) requestClose() }}>
    <div className="create-project-dialog" role="dialog" aria-modal="true" aria-labelledby="create-project-title" aria-describedby="create-project-description" ref={dialog}>
      <header className="create-project-head"><div><h2 id="create-project-title">Create a Project</h2><p id="create-project-description">Give your project a name to get started.</p></div><button type="button" className="create-project-close" aria-label="Close" onClick={requestClose} disabled={busy}><X size={19} /></button></header>
      <form onSubmit={(event) => void submit(event)} className="create-project-form">
        <div className="create-project-body">
          <div className="create-project-field"><label htmlFor="project-name">Project name</label><input ref={first} id="project-name" maxLength={120} placeholder="e.g. E-commerce Website Redesign" value={name} onChange={(event) => setName(event.target.value)} required /></div>
          <div className="create-project-field"><label htmlFor="project-client">Client name <span>Optional</span></label><input id="project-client" maxLength={120} placeholder="e.g. Acme Technologies" value={client} onChange={(event) => setClient(event.target.value)} /></div>
          {error && <p role="alert" className="create-project-error">{error}</p>}
        </div>
        <footer className="create-project-footer"><button type="button" className="create-project-cancel" onClick={requestClose} disabled={busy}>Cancel</button><button type="submit" className="create-project-submit" disabled={!name.trim() || busy}>{busy && <span className="button-spinner" />}{busy ? 'Creating project...' : 'Create Project'}</button></footer>
      </form>
      {discard && <div className="create-project-confirm" role="alertdialog" aria-modal="true" aria-labelledby="discard-title"><div><h3 id="discard-title">Discard this project?</h3><p>Your entered details will be lost.</p><div><button type="button" autoFocus onClick={() => setDiscard(false)}>Keep editing</button><button type="button" onClick={close}>Discard</button></div></div></div>}
    </div>
  </div>
}
