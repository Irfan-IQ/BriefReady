import { useEffect, useState } from 'react'
import { useApi } from '../lib/hooks'
import type { ProjectKnowledge } from '../types/api'

interface Props { projectId: string; refreshKey: string }

export function ProjectContextPanel({ projectId, refreshKey }: Props) {
  const api = useApi()
  const [knowledge, setKnowledge] = useState<ProjectKnowledge | null>(null)
  const [context, setContext] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    let active = true
    api.getProjectKnowledge(projectId).then((value) => {
      if (active) { setKnowledge(value); setContext(value.shared_context) }
    }).catch((reason: Error) => { if (active) setError(reason.message) })
    return () => { active = false }
  }, [api, projectId, refreshKey])

  async function save() {
    setBusy(true); setError(''); setNotice('')
    try {
      const value = await api.saveProjectContext(projectId, context)
      setKnowledge(await api.getProjectKnowledge(projectId))
      setContext(value.shared_context)
      setNotice('Project context saved. Future analyses can use it.')
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy(false) }
  }

  return <section className="card tool-panel" aria-labelledby="project-context-heading">
    <div className="tool-panel-head"><h3 id="project-context-heading">Project context</h3><span className="tool-panel-sub">Shared across chats</span></div>
    {error && <p role="alert" className="message-banner error-banner">{error}</p>}
    {notice && <p role="status" className="message-banner success-banner">{notice}</p>}
    {!knowledge ? <p role="status" className="tool-panel-note">Loading project knowledge…</p> : <div className="phase-grid">
      <div>
        <label htmlFor="shared-context" className="tool-field-label">Background and preferences</label>
        <textarea id="shared-context" className="phase-textarea" value={context} onChange={(event) => setContext(event.target.value)} maxLength={20000} placeholder="Client preferences, existing work, team conventions…" />
        <div className="phase-actions"><small>{context.length}/20,000</small><button type="button" className="primary-button" disabled={busy || context === knowledge.shared_context} onClick={save}>{busy ? 'Saving…' : 'Save'}</button></div>
      </div>
      <div className="knowledge-summary">
        <h4>Project knowledge</h4>
        <details><summary>Confirmed requirements ({knowledge.confirmed_requirements.length})</summary><ul>{knowledge.confirmed_requirements.map((item, index) => <li key={`${item.id}-${index}`}>{item.statement}</li>)}</ul></details>
        <details><summary>Unresolved requirements ({knowledge.unresolved_requirements.length})</summary><ul>{knowledge.unresolved_requirements.map((item, index) => <li key={`${item.id}-${index}`}>{item.statement}</li>)}</ul></details>
        <details><summary>Open questions ({knowledge.open_questions.length})</summary><ul>{knowledge.open_questions.map((item, index) => <li key={`${item.id}-${index}`}>{item.question}</li>)}</ul></details>
        {knowledge.latest_brief_markdown && <details><summary>Latest brief</summary><pre>{knowledge.latest_brief_markdown}</pre></details>}
      </div>
    </div>}
  </section>
}
