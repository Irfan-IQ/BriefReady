import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Bell, ChevronDown, ChevronLeft, ChevronRight, Folder, House, Info, Layers3, LogOut, Menu, MessageCircle, Plus, Settings, UserRound, X } from 'lucide-react'
import { useAuth, useGuestMigration } from '../lib/auth'
import { useApi, useProjects } from '../lib/hooks'
import type { Chat, Project } from '../types/api'

export interface WorkspaceContext {
  projects: Project[]
  chats: Chat[]
  loading: boolean
  error: string
  openProjectCreate: () => void
}

export function relativeTime(value: string) {
  const minutes = Math.max(0, Math.floor((Date.now() - Date.parse(value)) / 60000))
  if (!Number.isFinite(minutes)) return ''
  if (minutes < 1) return 'Just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return `${hours} hr ago`
  const days = Math.floor(hours / 24)
  return `${days} ${days === 1 ? 'day' : 'days'} ago`
}

function readCollapsed() {
  try { return localStorage.getItem('briefready:sidebar:collapsed') === '1' } catch { return false }
}

export function AppLayout() {
  const api = useApi()
  const navigate = useNavigate()
  const location = useLocation()
  const { state: authState, logout } = useAuth()
  const { migrationError, dismissMigrationError } = useGuestMigration()
  const { data: projects, error: projectsError, loading, reload } = useProjects()
  const [allChats, setAllChats] = useState<Record<string, Chat[]>>({})
  const [chatError, setChatError] = useState('')
  const [collapsed, setCollapsed] = useState(readCollapsed)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [projectsOpen, setProjectsOpen] = useState(true)
  const [chatsOpen, setChatsOpen] = useState(true)
  const [menu, setMenu] = useState<'new' | 'notifications' | 'profile' | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [projectName, setProjectName] = useState('')
  const [busy, setBusy] = useState(false)
  const [createError, setCreateError] = useState('')
  const previousPath = useRef(location.pathname)
  const [newRef, notificationRef, profileRef] = [useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null)]

  useEffect(() => {
    if (previousPath.current === location.pathname) return
    previousPath.current = location.pathname
    setMobileOpen(false); setMenu(null); reload()
  }, [location.pathname, reload])
  useEffect(() => {
    if (!projects) { setAllChats({}); return }
    let active = true
    Promise.all(projects.map(async (project) => [project.id, await api.listChats(project.id)] as const))
      .then((pairs) => { if (active) { setAllChats(Object.fromEntries(pairs)); setChatError('') } })
      .catch((reason: Error) => { if (active) setChatError(reason.message) })
    return () => { active = false }
  }, [api, projects])
  useEffect(() => {
    if (!menu) return
    function close(event: MouseEvent) {
      const target = event.target as Node
      if (![newRef, notificationRef, profileRef].some((ref) => ref.current?.contains(target))) setMenu(null)
    }
    function escape(event: KeyboardEvent) { if (event.key === 'Escape') setMenu(null) }
    document.addEventListener('mousedown', close)
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', escape) }
  }, [menu])
  useEffect(() => {
    if (!createOpen) return
    function escape(event: KeyboardEvent) { if (event.key === 'Escape') setCreateOpen(false) }
    document.addEventListener('keydown', escape)
    return () => document.removeEventListener('keydown', escape)
  }, [createOpen])

  const sortedProjects = useMemo(() => [...(projects ?? [])].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)), [projects])
  const chats = useMemo(() => Object.values(allChats).flat().sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)), [allChats])
  const userName = authState.kind === 'user' ? authState.user.display_name?.trim() || authState.user.email.split('@')[0] : ''
  const initials = userName.split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('')
  function toggleSidebar() {
    setCollapsed((value) => {
      try { localStorage.setItem('briefready:sidebar:collapsed', value ? '0' : '1') } catch { /* storage unavailable */ }
      return !value
    })
  }
  function openProjectCreate() { setMenu(null); setMobileOpen(false); setCreateError(''); setCreateOpen(true) }
  async function createProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectName.trim() || busy) return
    setBusy(true); setCreateError('')
    try {
      const project = await api.createProject(projectName.trim())
      setCreateOpen(false); setProjectName(''); reload()
      navigate(`/app/p/${project.id}`)
    } catch (reason) { setCreateError((reason as Error).message) }
    finally { setBusy(false) }
  }
  async function signOut() {
    try { await logout(); setMenu(null); navigate('/') }
    catch (reason) { setChatError((reason as Error).message) }
  }

  return <div className={`app-shell br-shell ${collapsed ? 'br-collapsed' : ''} ${mobileOpen ? 'sidebar-open' : ''}`}>
    <header className="br-topbar">
      <button type="button" className="br-mobile-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={22} /></button>
      <Link to="/" className="br-brand"><Layers3 size={29} fill="currentColor" strokeWidth={1.5} /><span>BriefReady</span></Link>
      <nav className="br-topnav" aria-label="Main navigation">
        <NavLink to="/" end className={({ isActive }) => `br-toplink ${isActive ? 'active' : ''}`}><House size={19} />Workspace</NavLink>
        <NavLink to="/about" className={({ isActive }) => `br-toplink ${isActive ? 'active' : ''}`}><Info size={19} />About Us</NavLink>
      </nav>
      <div className="br-toptools">
        <div className="br-dropdown-anchor" ref={notificationRef}>
          <button type="button" className="br-icon-button" aria-label="Notifications" aria-expanded={menu === 'notifications'} onClick={() => setMenu(menu === 'notifications' ? null : 'notifications')}><Bell size={22} /></button>
          {menu === 'notifications' && <div className="br-dropdown br-notifications"><strong>Notifications</strong><div className="br-dropdown-empty"><Bell size={24} /><b>You're all caught up</b><span>No notifications yet.</span></div></div>}
        </div>
        <div className="br-dropdown-anchor" ref={profileRef}>
          <button type="button" className="br-avatar" aria-label="Profile" aria-expanded={menu === 'profile'} onClick={() => setMenu(menu === 'profile' ? null : 'profile')}>{authState.kind === 'user' ? initials : <UserRound size={19} />}</button>
          {menu === 'profile' && <div className="br-dropdown br-profile">{authState.kind === 'user' ? <><div className="br-profile-summary"><span className="br-avatar">{initials}</span><span><b title={userName}>{userName}</b><small title={authState.user.email}>{authState.user.email}</small></span></div><Link to="/app/settings"><Settings size={16} />Settings</Link><button type="button" onClick={() => void signOut()}><LogOut size={16} />Sign out</button></> : <><strong>Guest user</strong><Link to="/login">Log in</Link><Link to="/signup">Sign up</Link></>}</div>}
        </div>
      </div>
    </header>
    <div className={`sidebar-scrim ${mobileOpen ? 'open' : ''}`} onClick={() => setMobileOpen(false)} aria-hidden={!mobileOpen} />
    <aside className="sidebar br-sidebar" aria-label="Workspace navigation">
      <div className="br-sidebar-controls"><button type="button" className="br-collapse-control" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={toggleSidebar}>{collapsed ? <ChevronRight size={19} /> : <ChevronLeft size={19} />}</button><button type="button" className="br-drawer-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={19} /></button></div>
      <div className="br-new-anchor" ref={newRef}><button type="button" className="br-new-project" aria-label="New" aria-expanded={menu === 'new'} title="New" onClick={() => setMenu(menu === 'new' ? null : 'new')}><Plus size={19} /><span>New</span></button>
        {menu === 'new' && <div className="br-dropdown br-new-menu"><button type="button" onClick={openProjectCreate}><Folder size={19} /><span><b>New Project</b><small>Create a project and organise work.</small></span></button><Link to="/app/new" onClick={() => setMenu(null)}><MessageCircle size={19} /><span><b>New Chat</b><small>Analyse a new client request.</small></span></Link></div>}
      </div>
      <section className="br-sidebar-section"><button type="button" className="br-sidebar-heading" aria-expanded={projectsOpen} title="Projects" onClick={() => setProjectsOpen(!projectsOpen)}><span>Projects</span><ChevronDown size={17} className={projectsOpen ? 'open' : ''} /></button>
        {projectsOpen && <div className="br-project-list">{sortedProjects.slice(0, 8).map((item) => <NavLink key={item.id} to={`/app/p/${item.id}`} title={item.name} className="br-project-row"><Folder size={19} /><span><strong>{item.name}</strong><small>{(allChats[item.id] ?? []).length} {(allChats[item.id] ?? []).length === 1 ? 'chat' : 'chats'} · {relativeTime(item.updated_at)}</small></span></NavLink>)}{!loading && sortedProjects.length === 0 && <p className="br-empty-side">No projects yet.</p>}</div>}
      </section>
      <section className="br-sidebar-section br-recent-section"><button type="button" className="br-sidebar-heading" aria-expanded={chatsOpen} title="Recent chats" onClick={() => setChatsOpen(!chatsOpen)}><span>Recent Chats</span><ChevronDown size={17} className={chatsOpen ? 'open' : ''} /></button>
        {chatsOpen && <div className="br-recent-list">{chats.slice(0, 8).map((item) => <Link key={item.id} to={`/app/p/${item.project_id}/c/${item.id}`} title={item.title} className="br-recent-row"><MessageCircle size={18} /><span>{item.title}</span></Link>)}{!loading && chats.length === 0 && <p className="br-empty-side">No chats yet.</p>}</div>}
      </section>
    </aside>
    <main className="main-content br-main">
      {migrationError && <div role="status" className="migration-banner">{migrationError}<button type="button" aria-label="Dismiss migration notice" onClick={dismissMigrationError}><X size={14} /></button></div>}
      {chatError && <div role="alert" className="message-banner error-banner br-shell-error">{chatError}<button type="button" aria-label="Dismiss error" onClick={() => setChatError('')}><X size={14} /></button></div>}
      <Outlet context={{ projects: sortedProjects, chats, loading, error: projectsError || chatError, openProjectCreate } satisfies WorkspaceContext} />
    </main>
    {createOpen && <div role="presentation" className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) setCreateOpen(false) }}><div role="dialog" aria-modal="true" aria-label="New project" className="modal-card card"><div className="modal-head"><h3>New project</h3><button type="button" className="icon-button" aria-label="Close" onClick={() => setCreateOpen(false)}><X size={16} /></button></div><form onSubmit={createProject} className="create-row"><label htmlFor="new-project-name">Project name</label><input id="new-project-name" autoFocus maxLength={120} placeholder="Client or project name" value={projectName} onChange={(event) => setProjectName(event.target.value)} /><button type="submit" className="primary-button" disabled={busy || !projectName.trim()}>{busy ? 'Creating…' : 'Create project'}</button></form>{createError && <div role="alert" className="message-banner error-banner inline">{createError}</div>}</div></div>}
  </div>
}
