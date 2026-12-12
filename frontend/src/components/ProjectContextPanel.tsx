import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { ProjectKnowledge } from '../types/api'

interface Props { projectId: string; refreshKey: string }

export function ProjectContextPanel({ projectId, refreshKey }: Props) {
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
  }, [projectId, refreshKey])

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

  return <section className="phase-panel" aria-labelledby="project-context-heading">
    <div className="section-heading"><div><span className="section-kicker">SHARED ACROSS CONVERSATIONS</span><h3 id="project-context-heading">Project context</h3></div></div>
    {error && <p role="alert" className="message-banner error-banner">{error}</p>}
    {notice && <p role="status" className="message-banner success-banner">{notice}</p>}
    {!knowledge ? <p role="status">Loading project knowledge…</p> : <div className="phase-grid">
      <div>
        <label htmlFor="shared-context"><strong>Background and preferences</strong></label>
        <p className="field-help">Add durable context that applies to future requests. Keep client statements in their original request.</p>
        <textarea id="shared-context" className="phase-textarea" value={context} onChange={(event) => setContext(event.target.value)} maxLength={20000} placeholder="Client preferences, existing work, team conventions…" />
        <div className="phase-actions"><small>{context.length}/20,000</small><button type="button" className="primary-button" disabled={busy || context === knowledge.shared_context} onClick={save}>{busy ? 'Saving…' : 'Save context'}</button></div>
      </div>
      <div className="knowledge-summary">
        <h4>Project knowledge</h4>
        <p>Collected from saved analyses across this project.</p>
        <details><summary>Confirmed requirements ({knowledge.confirmed_requirements.length})</summary><ul>{knowledge.confirmed_requirements.map((item, index) => <li key={`${item.id}-${index}`}>{item.statement}</li>)}</ul></details>
        <details><summary>Unresolved requirements ({knowledge.unresolved_requirements.length})</summary><ul>{knowledge.unresolved_requirements.map((item, index) => <li key={`${item.id}-${index}`}>{item.statement}</li>)}</ul></details>
        <details><summary>Open questions ({knowledge.open_questions.length})</summary><ul>{knowledge.open_questions.map((item, index) => <li key={`${item.id}-${index}`}>{item.question}</li>)}</ul></details>
        {knowledge.latest_brief_markdown && <details><summary>Latest brief</summary><pre>{knowledge.latest_brief_markdown}</pre></details>}
      </div>
    </div>}
  </section>
}
