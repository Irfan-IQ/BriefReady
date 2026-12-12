import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import sample from '../../../shared/fixtures/analysis-full-pipeline.json'
import { api, isMockMode } from '../lib/api'
import { useProject, useRuns } from '../lib/hooks'
import type { ClientInput } from '../types/api'

export function Conversation() {
  const { projectId, chatId } = useParams()
  const { data: project } = useProject(projectId)
  const { data: runs, reload: reloadRuns, loading } = useRuns(projectId, chatId)
  const navigate = useNavigate()
  const [requestText, setRequestText] = useState(isMockMode ? sample.input.text : '')
  const [projectType, setProjectType] = useState<ClientInput['project_type']>('software')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !chatId || !requestText.trim()) return
    setBusy(true); setError('')
    try {
      const created = await api.createAnalysis(projectId, chatId, { text: requestText, source_id: 'client_request', project_type: projectType })
      reloadRuns()
      navigate(`/app/p/${projectId}/c/${chatId}/r/${created.id}/review`)
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy(false) }
  }

  if (!projectId || !chatId) return null

  return (
    <div className="content-wrap">
      <div className="breadcrumb">
        <Link to={`/app/p/${projectId}`}>{project?.name ?? 'Project'}</Link>
      </div>

      <form onSubmit={submit} className="intake-card" aria-label="Client request">
        <textarea value={requestText} onChange={(event) => setRequestText(event.target.value)} placeholder="Paste a client email, meeting note, or project request…" />
        <div className="intake-actions">
          <label className="project-type-field">
            <select value={projectType} onChange={(event) => setProjectType(event.target.value as ClientInput['project_type'])}>
              <option value="software">Software</option>
              <option value="other">Other</option>
              <option value="unknown">Unknown</option>
            </select>
          </label>
          <button type="submit" className="primary-button" disabled={busy || !requestText.trim()}>
            {busy ? <><span className="button-spinner" /> Analysing…</> : 'Analyse request'}
          </button>
        </div>
        {isMockMode && <p className="sample-note">Sample mode — the prefilled request shows a full example analysis.</p>}
      </form>

      {error && <div role="alert" className="message-banner error-banner">{error}</div>}

      <section className="history-section" aria-labelledby="history-heading">
        <div className="section-heading"><h3 id="history-heading">Analyses</h3><span className="section-meta">{runs?.length ?? 0}</span></div>
        {loading && !runs ? <p>Loading…</p> : !runs || runs.length === 0 ? (
          <div className="history-empty">No analyses yet.</div>
        ) : (
          <div className="run-list">
            {runs.map((item) => (
              <Link key={item.id} to={`/app/p/${projectId}/c/${chatId}/r/${item.id}/review`} className="run-card">
                <span className="run-card-copy"><strong>{item.input_preview}</strong><small>Open analysis →</small></span>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
