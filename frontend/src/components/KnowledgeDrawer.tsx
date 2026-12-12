import { useEffect, useState } from 'react'
import { X, CheckCircle2, AlertCircle, HelpCircle, Save } from 'lucide-react'
import { useApi } from '../lib/hooks'
import type { ProjectKnowledge } from '../types/api'

interface Props {
  projectId: string
  open: boolean
  onClose: () => void
}

export function KnowledgeDrawer({ projectId, open, onClose }: Props) {
  const api = useApi()
  const [knowledge, setKnowledge] = useState<ProjectKnowledge | null>(null)
  const [context, setContext] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    if (!open) return
    let active = true
    api.getProjectKnowledge(projectId)
      .then((value) => { if (active) { setKnowledge(value); setContext(value.shared_context); setError(''); setNotice('') } })
      .catch((reason: Error) => { if (active) setError(reason.message) })
    return () => { active = false }
  }, [api, projectId, open])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape' && open) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  async function save() {
    setSaving(true); setError(''); setNotice('')
    try {
      await api.saveProjectContext(projectId, context)
      setKnowledge(await api.getProjectKnowledge(projectId))
      setNotice('Project context saved.')
    } catch (reason) { setError((reason as Error).message) }
    finally { setSaving(false) }
  }

  const dirty = knowledge ? context !== knowledge.shared_context : false

  return (
    <>
      <div className={`drawer-scrim ${open ? 'open' : ''}`} onClick={onClose} aria-hidden={!open} />
      <aside className={`drawer ${open ? 'open' : ''}`} aria-hidden={!open} aria-label="Project knowledge">
        <header className="drawer-head">
          <h2>Project knowledge</h2>
          <button type="button" className="icon-button" aria-label="Close drawer" onClick={onClose}><X size={16} /></button>
        </header>
        <div className="drawer-body">
          {error && <div role="alert" className="message-banner error-banner">{error}</div>}
          {notice && <div role="status" className="message-banner success-banner">{notice}</div>}
          {!knowledge ? <p className="muted-note">Loading…</p> : <>
            <section className="drawer-section">
              <label htmlFor="drawer-context"><strong>Shared context</strong></label>
              <p className="muted-note">Durable background that applies to future requests in this project.</p>
              <textarea id="drawer-context" className="phase-textarea" value={context} onChange={(event) => setContext(event.target.value)} maxLength={20000} />
              <div className="drawer-actions">
                <small>{context.length}/20,000</small>
                <button type="button" className="primary-button" onClick={save} disabled={saving || !dirty}><Save size={13} /> {saving ? 'Saving…' : 'Save'}</button>
              </div>
            </section>

            <section className="drawer-section">
              <h3><CheckCircle2 size={14} className="drawer-icon confirmed" aria-hidden /> Confirmed requirements <span className="count">{knowledge.confirmed_requirements.length}</span></h3>
              {knowledge.confirmed_requirements.length === 0 ? <p className="muted-note">Nothing confirmed yet.</p> : (
                <ul className="drawer-list">
                  {knowledge.confirmed_requirements.map((item) => <li key={item.id}>{item.statement}</li>)}
                </ul>
              )}
            </section>

            <section className="drawer-section">
              <h3><AlertCircle size={14} className="drawer-icon unclear" aria-hidden /> Unresolved requirements <span className="count">{knowledge.unresolved_requirements.length}</span></h3>
              {knowledge.unresolved_requirements.length === 0 ? <p className="muted-note">Nothing unresolved.</p> : (
                <ul className="drawer-list">
                  {knowledge.unresolved_requirements.map((item) => <li key={item.id}>{item.statement}</li>)}
                </ul>
              )}
            </section>

            <section className="drawer-section">
              <h3><HelpCircle size={14} className="drawer-icon" aria-hidden /> Open questions <span className="count">{knowledge.open_questions.length}</span></h3>
              {knowledge.open_questions.length === 0 ? <p className="muted-note">All questions answered or none.</p> : (
                <ul className="drawer-list">
                  {knowledge.open_questions.map((item) => <li key={item.id}>{item.question}</li>)}
                </ul>
              )}
            </section>
          </>}
        </div>
      </aside>
    </>
  )
}
