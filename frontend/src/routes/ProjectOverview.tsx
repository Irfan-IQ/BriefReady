import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { MessageSquare, Plus, Mail, CheckCircle2, AlertCircle, FileText } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useApi, useChats, useFocusComposerShortcut, useProject, useProjectKnowledge } from '../lib/hooks'
import { ProjectContextPanel } from '../components/ProjectContextPanel'
import { ChatComposer, type ChatComposerHandle } from '../components/ChatComposer'
import type { GmailConnectionStatus } from '../types/gmail'

export function ProjectOverview() {
  const api = useApi()
  const navigate = useNavigate()
  const { projectId } = useParams()
  const { data: project } = useProject(projectId)
  const { data: chats, reload: reloadChats, loading } = useChats(projectId)
  const knowledge = useProjectKnowledge(projectId, 1)
  const [blankBusy, setBlankBusy] = useState(false)
  const [blankError, setBlankError] = useState('')
  const composerRef = useRef<ChatComposerHandle>(null)
  useFocusComposerShortcut(composerRef)

  async function createBlankChat() {
    if (!projectId) return
    setBlankBusy(true)
    setBlankError('')
    try {
      const chat = await api.createChat(projectId, 'New chat')
      reloadChats()
      navigate(`/app/p/${projectId}/c/${chat.id}`)
    } catch (reason) {
      setBlankError((reason as Error).message)
    } finally {
      setBlankBusy(false)
    }
  }

  if (!projectId) return null

  const confirmedCount = knowledge.data?.confirmed_requirements.length ?? 0
  const unresolvedCount = knowledge.data?.unresolved_requirements.length ?? 0
  const openQuestions = knowledge.data?.open_questions.length ?? 0
  const latestBrief = knowledge.data?.latest_brief_markdown ?? ''

  return (
    <div className="content-wrap">
      <header className="overview-hero">
        <div>
          <span className="page-eyebrow">Project</span>
          <h1 className="page-title">{project?.name ?? 'Project'}</h1>
          <p className="page-sub">Shared context, chats and briefs live here. Analyses keep their evidence trail.</p>
        </div>
        <div className="overview-metrics">
          <span><strong>{chats?.length ?? 0}</strong>chats</span>
          <span><strong>{confirmedCount}</strong>confirmed</span>
          <span><strong>{unresolvedCount}</strong>unresolved</span>
          <span><strong>{openQuestions}</strong>open questions</span>
        </div>
      </header>

      <ChatComposer
        ref={composerRef}
        scope={{ kind: 'project', projectId }}
        defaultProjectType={project?.project_type}
        heading="New chat in this project"
        subheading="Paste a client message — a chat is created automatically and the analysis runs."
        onAfterSubmit={reloadChats}
      />

      <div className="overview-grid">
        <section className="card overview-card">
          <div className="card-head">
            <h3>Conversations</h3>
            <span className="card-count">{chats?.length ?? 0}</span>
          </div>
          <div className="chat-list-actions">
            <button
              type="button"
              className="ghost-button"
              onClick={() => void createBlankChat()}
              disabled={blankBusy}
            >
              <Plus size={13} aria-hidden /> {blankBusy ? 'Creating…' : 'New blank chat'}
            </button>
          </div>
          {blankError && <div role="alert" className="message-banner error-banner inline">{blankError}</div>}
          {loading && !chats ? <p className="muted-note">Loading…</p> : chats && chats.length === 0 ? (
            <div className="empty-card inline"><h3>No chats yet</h3><p>Paste a message above to start one.</p></div>
          ) : (
            <ul className="chat-list">
              {chats?.map((chat) => (
                <li key={chat.id}>
                  <Link to={`/app/p/${projectId}/c/${chat.id}`} className="run-card">
                    <MessageSquare size={14} aria-hidden />
                    <span className="run-card-copy"><strong>{chat.title}</strong><small>Open →</small></span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <div className="overview-aside">
          <section className="card overview-card">
            <div className="card-head"><h3>Settled decisions</h3><CheckCircle2 size={16} className="card-head-icon confirmed" aria-hidden /></div>
            {confirmedCount === 0 ? <p className="muted-note">Nothing confirmed across chats yet.</p> : (
              <ul className="knowledge-list">
                {knowledge.data!.confirmed_requirements.slice(0, 4).map((item) => (
                  <li key={item.id}><span className="status-dot status-dot-confirmed" />{item.statement}</li>
                ))}
              </ul>
            )}
            {confirmedCount > 4 && <small className="card-more">+{confirmedCount - 4} more in analyses</small>}
          </section>

          <section className="card overview-card">
            <div className="card-head"><h3>Still open</h3><AlertCircle size={16} className="card-head-icon unclear" aria-hidden /></div>
            {unresolvedCount === 0 && openQuestions === 0 ? <p className="muted-note">Nothing left to ask.</p> : (
              <ul className="knowledge-list">
                {knowledge.data?.open_questions.slice(0, 3).map((item) => (
                  <li key={item.id}><span className="status-dot status-dot-unclear" />{item.question}</li>
                ))}
                {knowledge.data?.unresolved_requirements.slice(0, 2).map((item) => (
                  <li key={item.id}><span className="status-dot status-dot-missing" />{item.statement}</li>
                ))}
              </ul>
            )}
          </section>

          <section className="card overview-card">
            <div className="card-head"><h3>Latest brief</h3><FileText size={16} className="card-head-icon" aria-hidden /></div>
            {latestBrief ? (
              <pre className="latest-brief">{latestBrief.slice(0, 480)}{latestBrief.length > 480 ? '…' : ''}</pre>
            ) : <p className="muted-note">No brief yet. Run an analysis to generate one.</p>}
          </section>

          <GmailCard />
        </div>
      </div>

      <section className="overview-context">
        <ProjectContextPanel projectId={projectId} refreshKey={`${projectId}-overview`} />
      </section>
    </div>
  )
}

function GmailCard() {
  const api = useApi()
  const [status, setStatus] = useState<GmailConnectionStatus | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    api.gmailStatus()
      .then((value) => { if (active) setStatus(value) })
      .catch((reason: Error) => { if (active) setError(reason.message) })
    return () => { active = false }
  }, [api])

  if (isMockMode) {
    return (
      <section className="card overview-card">
        <div className="card-head"><h3>Gmail</h3><Mail size={16} className="card-head-icon" aria-hidden /></div>
        <p className="muted-note">Gmail is available when the backend API is enabled. Mock mode stores everything locally.</p>
      </section>
    )
  }

  return (
    <section className="card overview-card">
      <div className="card-head"><h3>Gmail</h3><Mail size={16} className="card-head-icon" aria-hidden /></div>
      {error && <p className="muted-note">Gmail unavailable: {error}</p>}
      {!status && !error && <p className="muted-note">Checking Gmail connection…</p>}
      {status && !status.connected && <p className="muted-note">Not connected. Open a chat and use the Gmail tab to connect.</p>}
      {status?.connected && <p className="muted-note">Connected as <strong>{status.email}</strong>. Use the Gmail tab inside a chat to import messages.</p>}
    </section>
  )
}
