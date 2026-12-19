import { useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { ArrowRight, Folder, MessageCircle, Sparkles, UserRound } from 'lucide-react'
import { useAuth } from '../lib/auth'
import { projectActivityAt, relativeTime, type WorkspaceContext } from '../layout/workspaceContext'
import type { Chat, Project } from '../types/api'

export function Dashboard() {
  const { projects, chats, loading, error, openProjectCreate } = useOutletContext<WorkspaceContext>()
  const { state } = useAuth()
  const [tab, setTab] = useState<'projects' | 'chats'>('projects')
  const selected = tab
  const visible = selected === 'projects' ? projects : chats
  const shown = visible.slice(0, 4)
  const displayName = state.kind === 'user' ? state.user.display_name?.trim() || state.user.email.split('@')[0] : ''
  const isDemoUser = state.kind === 'user' && Boolean(state.user.is_demo)
  return <div className="br-home">
    <section className="br-welcome">
      <span className="br-welcome-icon"><UserRound size={30} /></span>
      <div><h2>{state.kind === 'user' ? `Welcome back, ${displayName}!` : state.kind === 'loading' ? 'Welcome to BriefReady' : 'Make BriefReady your workspace'}</h2><p>{state.kind === 'user' ? 'Continue your work, start a new project, or analyse a client request.' : state.kind === 'loading' ? 'Loading your workspace…' : 'Log in or create an account to save your projects and access your work across devices.'}</p></div>
      {state.kind === 'guest' && <div className="br-auth-actions"><Link to="/login" className="secondary-button">Log in</Link><Link to="/signup" className="primary-button">Sign up</Link></div>}
    </section>
    {isDemoUser && (
      <aside className="br-demo-cta" aria-label="Create a free BriefReady account">
        <span className="br-demo-cta-icon" aria-hidden><Sparkles size={18} /></span>
        <div className="br-demo-cta-copy">
          <strong>Enjoying BriefReady?</strong>
          <p>Create your own account to manage your projects, track changing requirements, and keep your work organized in one place.</p>
        </div>
        <Link to="/signup" className="br-demo-cta-btn">
          <span>Create Your Free Account</span>
          <ArrowRight size={16} aria-hidden />
        </Link>
      </aside>
    )}
    <section className="br-home-intro"><span>PROJECT SPACE</span><h1>Turn client requests into clear, actionable briefs</h1><p>Create a project to organise related work, or start a chat to analyse a client request independently.</p></section>
    <div className="br-action-grid"><button type="button" className="br-home-action project" onClick={openProjectCreate}><span className="br-home-action-icon"><Folder size={42} /></span><span className="br-home-action-copy"><strong>Start a Project</strong><small>Create a new project and keep all related chats, files and briefs in one place.</small></span><span className="br-action-arrow"><ArrowRight size={23} /></span></button><Link to="/app/new" className="br-home-action chat"><span className="br-home-action-icon"><MessageCircle size={42} /></span><span className="br-home-action-copy"><strong>Start a Chat</strong><small>Analyse a client request and create an actionable brief without setting up a project.</small></span><span className="br-action-arrow"><ArrowRight size={23} /></span></Link></div>
    <section className="br-home-recent">
      <h2>Recent</h2>
      <div className="br-recent-toolbar"><div className="br-recent-tabs" role="tablist" aria-label="Recent items"><button type="button" role="tab" aria-selected={selected === 'projects'} onClick={() => setTab('projects')}><Folder size={19} />Projects</button><button type="button" role="tab" aria-selected={selected === 'chats'} onClick={() => setTab('chats')}><MessageCircle size={19} />Chats</button></div><Link to={selected === 'projects' ? '/app/projects' : '/app/chats'}>View all <ArrowRight size={17} /></Link></div>
      {error && <div role="alert" className="message-banner error-banner">{error}</div>}
      {loading && <div className="loading-card"><span className="button-spinner" /> Loading workspace…</div>}
      {!loading && !error && shown.length === 0 && <div className="br-recent-empty"><strong>No {selected} yet</strong><p>{selected === 'projects' ? 'Start a project to organise your client requests, chats and briefs.' : 'Start a chat to turn your first client request into an actionable brief.'}</p>{selected === 'projects' ? <button type="button" className="primary-button" onClick={openProjectCreate}>Start a project</button> : <Link to="/app/new" className="primary-button">Start a chat</Link>}</div>}
      {!loading && <div className="br-recent-grid">{shown.map((item) => selected === 'projects' ? <RecentProject key={item.id} project={item as Project} chats={chats} /> : <RecentChat key={item.id} chat={item as Chat} project={projects.find((project) => project.id === (item as Chat).project_id)} />)}</div>}
    </section>
  </div>
}

function RecentProject({ project, chats }: { project: Project; chats: Chat[] }) {
  const chatCount = chats.filter((chat) => chat.project_id === project.id).length
  return <article className="br-recent-card"><Link to={`/app/p/${project.id}`} title={project.name} className="br-recent-card-link"><span className="br-recent-icon"><Folder size={27} /></span><span><strong>{project.name}</strong><small>{chatCount} {chatCount === 1 ? 'chat' : 'chats'} · Updated {relativeTime(projectActivityAt(project, chats))}</small></span></Link></article>
}

function RecentChat({ chat, project }: { chat: Chat; project?: Project }) {
  return <article className="br-recent-card"><Link to={chat.project_id ? `/app/p/${chat.project_id}/c/${chat.id}` : `/app/c/${chat.id}`} title={chat.title} className="br-recent-card-link"><span className="br-recent-icon blue"><MessageCircle size={27} /></span><span><strong>{chat.title}</strong><small>{project?.name ? `${project.name} · ` : ''}Updated {relativeTime(chat.updated_at)}</small></span></Link></article>
}
