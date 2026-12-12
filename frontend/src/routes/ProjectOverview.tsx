import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { MessageSquare, Plus } from 'lucide-react'
import { api } from '../lib/api'
import { useChats, useProject } from '../lib/hooks'
import { ProjectContextPanel } from '../components/ProjectContextPanel'

export function ProjectOverview() {
  const { projectId } = useParams()
  const { data: project } = useProject(projectId)
  const { data: chats, reload: reloadChats, loading } = useChats(projectId)
  const [chatTitle, setChatTitle] = useState('')
  const [busy, setBusy] = useState(false)

  async function createChat(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !chatTitle.trim()) return
    setBusy(true)
    try { await api.createChat(projectId, chatTitle); setChatTitle(''); reloadChats() }
    finally { setBusy(false) }
  }

  if (!projectId) return null

  return (
    <div className="content-wrap">
      <div className="page-title-row">
        <h1 className="page-title">{project?.name ?? 'Project'}</h1>
      </div>

      <div className="overview-grid">
        <section>
          <div className="section-heading"><h3>Conversations</h3><span className="section-meta">{chats?.length ?? 0}</span></div>
          <form onSubmit={createChat} className="nav-create-form inline">
            <input aria-label="New chat title" value={chatTitle} onChange={(event) => setChatTitle(event.target.value)} placeholder="New chat title" maxLength={120} />
            <button type="submit" className="primary-button" disabled={busy || !chatTitle.trim()}><Plus size={14} /> New chat</button>
          </form>
          {loading && !chats ? <p>Loading…</p> : chats && chats.length === 0 ? (
            <div className="empty-card"><h3>No chats yet</h3><p>Start a chat to analyse a client request.</p></div>
          ) : (
            <ul className="chat-list">
              {chats?.map((chat) => (
                <li key={chat.id}>
                  <Link to={`/app/p/${projectId}/c/${chat.id}`} className="run-card">
                    <MessageSquare size={14} aria-hidden />
                    <span className="run-card-copy"><strong>{chat.title}</strong><small>Open conversation →</small></span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
        <ProjectContextPanel projectId={projectId} refreshKey={`${projectId}-overview`} />
      </div>
    </div>
  )
}
