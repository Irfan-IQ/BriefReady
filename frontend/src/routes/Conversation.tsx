import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { FileText, Mail, FileUp, Mic, Sparkles } from 'lucide-react'
import sample from '../../../shared/fixtures/analysis-full-pipeline.json'
import { isMockMode } from '../lib/api'
import { useApi, useProject, useRuns } from '../lib/hooks'
import { GmailPanel } from '../components/GmailPanel'
import type { ClientInput } from '../types/api'

type Source = 'paste' | 'gmail' | 'pdf' | 'voice'

export function Conversation() {
  const api = useApi()
  const { projectId, chatId } = useParams()
  const { data: project } = useProject(projectId)
  const { data: runs, reload: reloadRuns, loading } = useRuns(projectId, chatId)
  const navigate = useNavigate()
  const [source, setSource] = useState<Source>('paste')
  const [requestText, setRequestText] = useState('')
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
    } catch (reason) { setError((reason as Error).message); setBusy(false) }
  }

  async function handleGmailImport(runId: string, importedChatId: string) {
    reloadRuns()
    navigate(`/app/p/${projectId}/c/${importedChatId}/r/${runId}/review`)
  }

  if (!projectId || !chatId) return null

  const tabs: { key: Source; label: string; icon: React.ReactNode; disabled?: boolean; soon?: boolean }[] = [
    { key: 'paste', label: 'Paste', icon: <FileText size={14} /> },
    { key: 'gmail', label: 'Gmail', icon: <Mail size={14} /> },
    { key: 'pdf', label: 'PDF', icon: <FileUp size={14} />, soon: true, disabled: true },
    { key: 'voice', label: 'Voice', icon: <Mic size={14} />, soon: true, disabled: true },
  ]

  return (
    <div className="content-wrap">
      <div className="breadcrumb">
        <Link to={`/app/p/${projectId}`}>{project?.name ?? 'Project'}</Link>
      </div>

      <header className="conversation-header">
        <h1 className="page-title">New analysis</h1>
        <p className="page-sub">Pick an input, paste or import the client's message, then run the pipeline.</p>
      </header>

      <section className="intake-shell card" aria-label="Client request">
        <div className="intake-tabs" role="tablist" aria-label="Input source">
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              role="tab"
              aria-selected={source === tab.key}
              disabled={tab.disabled}
              onClick={() => !tab.disabled && setSource(tab.key)}
              className={`intake-tab ${source === tab.key ? 'active' : ''} ${tab.disabled ? 'disabled' : ''}`}
            >
              {tab.icon}
              <span>{tab.label}</span>
              {tab.soon && <em>soon</em>}
            </button>
          ))}
        </div>

        {source === 'paste' && (
          <form onSubmit={submit} className="intake-form">
            <textarea
              value={requestText}
              onChange={(event) => setRequestText(event.target.value)}
              placeholder="Paste a client email, meeting note, or project request…"
              aria-label="Client request text"
            />
            <div className="intake-actions">
              <div className="intake-actions-left">
                <ProjectTypeControl value={projectType} onChange={setProjectType} />
                {isMockMode && (
                  <button type="button" className="ghost-button" onClick={() => setRequestText(sample.input.text)}>
                    <Sparkles size={13} /> Load sample request
                  </button>
                )}
              </div>
              <button type="submit" className="primary-button" disabled={busy || !requestText.trim()}>
                {busy ? 'Analysing…' : 'Analyse request'}
              </button>
            </div>
            {busy && <AnalysingLanes />}
            {isMockMode && !busy && (
              <p className="sample-note">Sample mode: load the prefilled bakery request or paste your own — new text stays free of invented findings.</p>
            )}
          </form>
        )}

        {source === 'gmail' && (
          <div className="intake-gmail">
            <GmailPanel projectId={projectId} chatId={chatId} runId={null} projectType={projectType} onImported={handleGmailImport} />
          </div>
        )}

        {source === 'pdf' && <ComingSoon label="PDF upload" detail="Pipeline supports text today. PDF ingestion is on the roadmap." />}
        {source === 'voice' && <ComingSoon label="Voice note" detail="Transcription + analyse is on the roadmap. Transcribe elsewhere and paste for now." />}
      </section>

      {error && <div role="alert" className="message-banner error-banner">{error}</div>}

      <section className="history-section" aria-labelledby="history-heading">
        <div className="section-heading"><h3 id="history-heading">Previous analyses</h3><span className="section-meta">{runs?.length ?? 0}</span></div>
        {loading && !runs ? <p className="muted-note">Loading…</p> : !runs || runs.length === 0 ? (
          <div className="history-empty">No analyses in this chat yet.</div>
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

function ProjectTypeControl({ value, onChange }: { value: ClientInput['project_type']; onChange: (value: ClientInput['project_type']) => void }) {
  const options: ClientInput['project_type'][] = ['software', 'other', 'unknown']
  return (
    <div className="segmented" role="radiogroup" aria-label="Project type">
      {options.map((option) => (
        <button
          key={option}
          type="button"
          role="radio"
          aria-checked={value === option}
          className={value === option ? 'active' : ''}
          onClick={() => onChange(option)}
        >
          {option === 'software' ? 'Software' : option === 'other' ? 'Other' : 'Unknown'}
        </button>
      ))}
    </div>
  )
}

function AnalysingLanes() {
  return (
    <div className="analysing" role="status" aria-live="polite">
      <span className="analysing-label">Analysing…</span>
      <div className="lanes">
        <div className="lane"><span>LLM</span><div className="lane-bar" /></div>
        <div className="lane"><span>NLP</span><div className="lane-bar" /></div>
        <div className="lane"><span>Regex</span><div className="lane-bar" /></div>
      </div>
      <p className="analysing-stage">Cross-checking · Classifying</p>
    </div>
  )
}

function ComingSoon({ label, detail }: { label: string; detail: string }) {
  return (
    <div className="coming-soon">
      <strong>{label} — coming soon.</strong>
      <p>{detail}</p>
    </div>
  )
}
