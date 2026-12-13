import { useEffect, useMemo } from 'react'
import { Link, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import { ChatComposer } from '../components/ChatComposer'
import { GmailPanel } from '../components/GmailPanel'
import { useRuns } from '../lib/hooks'
import type { AnalysisRunSummary } from '../types/api'
import type { WorkspaceContext } from '../layout/workspaceContext'

function latestRun(runs: AnalysisRunSummary[]): AnalysisRunSummary | null {
  return runs.reduce<{ item: AnalysisRunSummary; index: number } | null>((latest, item, index) => {
    const time = Date.parse(item.created_at)
    if (!latest) return { item, index }
    const latestTime = Date.parse(latest.item.created_at)
    // Invalid dates sort behind valid records; original API order breaks a tie.
    if ((Number.isFinite(time) ? time : -Infinity) > (Number.isFinite(latestTime) ? latestTime : -Infinity)) return { item, index }
    return latest
  }, null)?.item ?? null
}

/** Resolves a conversation URL to its newest saved analysis, when one exists. */
export function Conversation() {
  const params = useParams()
  const navigate = useNavigate()
  const projectId = params.projectId ?? 'standalone'
  const chatId = params.chatId
  const { projects, chats, refreshWorkspace } = useOutletContext<WorkspaceContext>()
  const project = projects.find((item) => item.id === projectId)
  const chat = chats.find((item) => item.id === chatId)
  const { data: runs, reload, loading, error } = useRuns(projectId, chatId)
  const savedRun = useMemo(() => runs ? latestRun(runs) : null, [runs])
  const base = params.projectId ? `/app/p/${params.projectId}/c/${chatId}` : `/app/c/${chatId}`

  useEffect(() => {
    if (!savedRun || !chatId) return
    navigate(`${base}/r/${savedRun.id}`, { replace: true })
  }, [base, chatId, navigate, savedRun])

  if (!chatId) return null
  if (loading || savedRun) return <div className="content-wrap"><div className="loading-card" role="status"><span className="button-spinner" /> Loading saved analysis...</div></div>
  if (error) return <div className="content-wrap"><div role="alert" className="message-banner error-banner">{error}<button type="button" className="secondary-button" onClick={reload}>Try again</button></div></div>

  // An existing conversation without a saved analysis keeps the first-request flow.
  return <div className="content-wrap">
    {project && <div className="breadcrumb"><Link to={`/app/p/${projectId}`}>{project.name}</Link></div>}
    <header className="conversation-header"><h1 className="page-title">{chat?.title ?? 'New chat'}</h1><p className="page-sub">Add details to begin your first analysis.</p></header>
    <ChatComposer scope={{ kind: 'project', projectId }} chatId={chatId} defaultProjectType={project?.project_type ?? 'unknown'} onAfterSubmit={() => { reload(); refreshWorkspace() }} compact />
    {project && <GmailPanel projectId={projectId} chatId={chatId} runId={null} projectType={project.project_type ?? 'unknown'} onImported={async () => { reload(); refreshWorkspace() }} />}
  </div>
}
