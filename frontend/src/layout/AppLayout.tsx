import { useEffect, useMemo, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useParams } from 'react-router-dom'
import { Bell, ChartNoAxesColumn, ChevronUp, Folder, House, Layers3, Menu, MessageCircle, MoreVertical, Plus, Search, Settings, X } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useAuth, useGuestMigration } from '../lib/auth'
import { useApi, useProjects } from '../lib/hooks'
import type { Chat } from '../types/api'

function relativeTime(value: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - new Date(value).getTime()) / 60000))
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} hr ago`
  const days = Math.floor(hours / 24)
  return `${days} ${days === 1 ? 'day' : 'days'} ago`
}

export function AppLayout() {
  const api = useApi()
  const { state: authState } = useAuth()
  const { migrationError, dismissMigrationError } = useGuestMigration()
  const { projectId, chatId, runId } = useParams()
  const location = useLocation()
  const { data: projects, reload: reloadProjects } = useProjects()
  const [allChats, setAllChats] = useState<Record<string, Chat[]>>({})
  const [projectName, setProjectName] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [busy, setBusy] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [lastPath, setLastPath] = useState(location.pathname)
  const [query, setQuery] = useState('')
  const [projectsOpen, setProjectsOpen] = useState(true)
  const [chatsOpen, setChatsOpen] = useState(true)

  if (location.pathname !== lastPath) {
    setLastPath(location.pathname)
    if (mobileOpen) setMobileOpen(false)
  }
  useEffect(() => {
    if (!projects?.length) return
    let active = true
    Promise.all(projects.map(async (project) => [project.id, await api.listChats(project.id)] as const))
      .then((pairs) => { if (active) setAllChats(Object.fromEntries(pairs)) })
      .catch(() => { if (active) setAllChats({}) })
    return () => { active = false }
  }, [api, projects, location.pathname])

  const visibleProjects = useMemo(() => (projects ?? []).filter((item) => item.name.toLowerCase().includes(query.toLowerCase())), [projects, query])
  const recentChats = useMemo(() => Object.values(allChats).flat().sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()).slice(0, 5), [allChats])
  const initials = authState.kind === 'user' ? (authState.user.display_name || authState.user.email).split(/\s+|@/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('') : 'BR'
  const analysisBase = projectId && chatId && runId ? `/app/p/${projectId}/c/${chatId}/r/${runId}` : ''

  async function createProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectName.trim()) return
    setBusy(true)
    try { await api.createProject(projectName); setProjectName(''); setShowCreate(false); reloadProjects() }
    finally { setBusy(false) }
  }

  return <div className={`app-shell br-shell ${mobileOpen ? 'sidebar-open' : ''}`}>
    <header className="br-topbar">
      <button type="button" className="br-mobile-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={21} /></button>
      <Link to="/app" className="br-brand"><Layers3 size={25} fill="currentColor" strokeWidth={1.5} /><span>BriefReady</span></Link>
      <nav className="br-topnav" aria-label="Main navigation">
        <NavLink to="/app" end className={({ isActive }) => `br-toplink ${isActive || location.pathname.includes('/r/') ? 'active' : ''}`}><House size={17} />Workspace</NavLink>
        <NavLink to={projectId ? `/app/p/${projectId}` : '/app'} className={() => `br-toplink ${projectId && !runId ? 'active' : ''}`}><Folder size={17} />Projects</NavLink>
        <Link to={analysisBase ? `${analysisBase}/review` : '/app'} className="br-toplink"><ChartNoAxesColumn size={17} />Reports</Link>
      </nav>
      <div className="br-toptools">
        <label className="br-search"><Search size={16} /><input aria-label="Search projects" placeholder="Search projects…" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        {isMockMode && <span className="br-sample-chip">Sample mode</span>}
        <button type="button" className="br-icon-button" aria-label="Notifications" title="Notifications coming soon" disabled><Bell size={19} /><span className="br-notification-dot" /></button>
        {authState.kind === 'user' ? <Link to="/app/settings" className="br-avatar" aria-label="Account settings">{initials}</Link> : <Link to="/login" className="br-avatar" aria-label="Log in">{initials}</Link>}
      </div>
    </header>
    <div className={`sidebar-scrim ${mobileOpen ? 'open' : ''}`} onClick={() => setMobileOpen(false)} aria-hidden={!mobileOpen} />
    <aside className="sidebar br-sidebar" aria-label="Workspace navigation">
      <button type="button" className="br-drawer-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={18} /></button>
      <button type="button" className="br-new-project" onClick={() => setShowCreate((value) => !value)}><Plus size={17} /> New Project</button>
      {showCreate && <form onSubmit={createProject} className="br-create-form"><input autoFocus aria-label="Project name" placeholder="Project name" maxLength={120} value={projectName} onChange={(event) => setProjectName(event.target.value)} /><button disabled={busy || !projectName.trim()} type="submit">Create</button></form>}
      <section className="br-sidebar-section">
        <button type="button" className="br-sidebar-heading" onClick={() => setProjectsOpen((value) => !value)} aria-expanded={projectsOpen}>Projects <ChevronUp size={16} className={projectsOpen ? '' : 'closed'} /></button>
        {projectsOpen && <div className="br-project-list">{visibleProjects.map((item) => {
          const chats = allChats[item.id] ?? []
          return <NavLink key={item.id} to={`/app/p/${item.id}`} className={`br-project-row ${projectId === item.id ? 'active' : ''}`}>
            <Folder size={19} /><span><strong>{item.name}</strong><small>{chats.length} {chats.length === 1 ? 'chat' : 'chats'} · {relativeTime(item.updated_at)}</small></span>{projectId === item.id && <MoreVertical size={16} />}
          </NavLink>
        })}{visibleProjects.length === 0 && <p className="br-empty-side">{query ? 'No matching projects.' : 'No projects yet.'}</p>}</div>}
      </section>
      <section className="br-sidebar-section br-recent-section">
        <button type="button" className="br-sidebar-heading" onClick={() => setChatsOpen((value) => !value)} aria-expanded={chatsOpen}>Recent Chats <ChevronUp size={16} className={chatsOpen ? '' : 'closed'} /></button>
        {chatsOpen && <div className="br-recent-list">{recentChats.map((item) => <Link key={item.id} to={`/app/p/${item.project_id}/c/${item.id}`} className="br-recent-row"><MessageCircle size={17} /><span>{item.title}</span></Link>)}{recentChats.length === 0 && <p className="br-empty-side">No conversations yet.</p>}</div>}
      </section>
      {!isMockMode && authState.kind === 'user' && <Link to="/app/settings" className="br-sidebar-settings"><Settings size={16} /> Settings</Link>}
    </aside>
    <main className="main-content br-main">
      {migrationError && <div role="status" className="migration-banner">{migrationError}<button type="button" aria-label="Dismiss migration notice" onClick={dismissMigrationError}><X size={14} /></button></div>}
      <Outlet />
    </main>
  </div>
}
