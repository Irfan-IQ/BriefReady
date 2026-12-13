import { Link, useOutletContext, useParams } from 'react-router-dom'
import { ChatComposer } from '../components/ChatComposer'
import { GmailPanel } from '../components/GmailPanel'
import { useRuns } from '../lib/hooks'
import type { WorkspaceContext } from '../layout/workspaceContext'

export function Conversation() {
  const params = useParams()
  const projectId = params.projectId ?? 'standalone'
  const chatId = params.chatId
  const { projects, chats, refreshWorkspace } = useOutletContext<WorkspaceContext>()
  const project = projects.find((item) => item.id === projectId)
  const chat = chats.find((item) => item.id === chatId)
  const { data: runs, reload, loading, error } = useRuns(projectId, chatId)
  if (!chatId) return null
  const base = project ? `/app/p/${projectId}/c/${chatId}` : `/app/c/${chatId}`

  return <div className="content-wrap">
    {project && <div className="breadcrumb"><Link to={`/app/p/${projectId}`}>{project.name}</Link></div>}
    <header className="conversation-header"><h1 className="page-title">{chat?.title ?? 'Chat'}</h1><p className="page-sub">Add more details to this request.</p></header>
    <ChatComposer scope={{ kind: 'project', projectId }} chatId={chatId} defaultProjectType={project?.project_type ?? 'unknown'} onAfterSubmit={() => { reload(); refreshWorkspace() }} compact />
    {project && <GmailPanel projectId={projectId} chatId={chatId} runId={null} projectType={project.project_type ?? 'unknown'} onImported={async () => { reload(); refreshWorkspace() }} />}
    {error && <div role="alert" className="message-banner error-banner">{error}</div>}
    <section className="history-section" aria-labelledby="history-heading">
      <div className="section-heading"><h3 id="history-heading">Previous analyses</h3><span className="section-meta">{runs?.length ?? 0}</span></div>
      {loading && !runs ? <p className="muted-note">Loading…</p> : !runs?.length ? <div className="history-empty">No analyses in this chat yet.</div> :
        <div className="run-list">{runs.map((item) => <Link key={item.id} to={`${base}/r/${item.id}`} className="run-card"><span className="run-card-copy"><strong>{item.input_preview}</strong><small>Open analysis →</small></span></Link>)}</div>}
    </section>
  </div>
}
