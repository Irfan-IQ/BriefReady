import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, Bell, ChevronDown, Folder, House, Info, LogOut, Menu, MessageCircle, MoreHorizontal, PanelLeftClose, PanelLeftOpen, Plus, Settings, Sparkles, UserRound, X, Wrench } from 'lucide-react'
import { BrandMark } from '../components/BrandMark'
import { FloatingMenu } from '../components/FloatingMenu'
import { Modal } from '../components/Modal'
import { useAuth, useGuestMigration } from '../lib/auth'
import { useApi, useProjects } from '../lib/hooks'
import type { Chat } from '../types/api'
import type { ProjectCreate } from '../types/api'
import { CreateProjectModal } from '../components/CreateProjectModal'
import { ProductUpdates } from '../components/ProductUpdates'
import { projectActivityAt, relativeTime, type WorkspaceContext } from './workspaceContext'


function readCollapsed() {
  try { return localStorage.getItem('briefready:sidebar:collapsed') === '1' } catch { return false }
}

export function AppLayout() {
  const api = useApi()
  const navigate = useNavigate()
  const location = useLocation()
  const isInformationPage = location.pathname === '/about' || location.pathname === '/under-the-hood'
  const { state: authState, logout } = useAuth()
  const { migrationError, dismissMigrationError } = useGuestMigration()
  const { data: projects, error: projectsError, loading, reload } = useProjects(!isInformationPage)
  const [allChats, setAllChats] = useState<Chat[]>([])
  const [chatRevision, setChatRevision] = useState(0)
  const [chatError, setChatError] = useState('')
  const [collapsed, setCollapsed] = useState(readCollapsed)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [projectsOpen, setProjectsOpen] = useState(true)
  const [chatsOpen, setChatsOpen] = useState(true)
  const [visibleChats, setVisibleChats] = useState(10)
  const [menu, setMenu] = useState<'new' | 'notifications' | 'profile' | null>(null)
  const [createOpen, setCreateOpen] = useState(false)
  const [projectNotice, setProjectNotice] = useState('')
  const [rowMenu, setRowMenu] = useState<{ kind: 'project' | 'chat'; id: string; anchor: HTMLElement } | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<{ kind: 'project'; id: string; name: string } | { kind: 'chat'; id: string; projectId: string; title: string } | null>(null)
  const [deleting, setDeleting] = useState(false)
  const previousPath = useRef(location.pathname)
  const updatesTrigger = useRef<HTMLButtonElement>(null)
  const [newRef, notificationRef, profileRef] = [useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null), useRef<HTMLDivElement>(null)]

  useEffect(() => {
    if (isInformationPage) return
    if (previousPath.current === location.pathname) return
    previousPath.current = location.pathname
    setMobileOpen(false); setMenu(null); reload(); setChatRevision((value) => value + 1)
  }, [isInformationPage, location.pathname, reload])
  useEffect(() => {
    if (isInformationPage) return
    let active = true
    api.listAllChats()
      .then((items) => { if (active) { setAllChats(items); setChatError('') } })
      .catch((reason: Error) => { if (active) setChatError(reason.message) })
    return () => { active = false }
  }, [api, chatRevision, isInformationPage])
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
  }, [menu, newRef, notificationRef, profileRef])

  const chats = useMemo(() => [...allChats].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)), [allChats])
  const sortedProjects = useMemo(() => [...(projects ?? [])].sort((a, b) => Date.parse(projectActivityAt(b, chats)) - Date.parse(projectActivityAt(a, chats))), [projects, chats])
  const userName = authState.kind === 'user' ? authState.user.display_name?.trim() || authState.user.email.split('@')[0] : ''
  const initials = userName.split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join('')
  function toggleSidebar() {
    setCollapsed((value) => {
      try { localStorage.setItem('briefready:sidebar:collapsed', value ? '0' : '1') } catch { /* storage unavailable */ }
      return !value
    })
  }
  useEffect(() => {
    if (!projectNotice) return
    const timer = window.setTimeout(() => setProjectNotice(''), 5000)
    return () => window.clearTimeout(timer)
  }, [projectNotice])

  function openProjectCreate() { setMenu(null); setMobileOpen(false); setCreateOpen(true) }
  function refreshWorkspace() { reload(); setChatRevision((value) => value + 1) }
  async function createProject(input: ProjectCreate) {
    const project = await api.createProject(input)
    refreshWorkspace()
    setProjectNotice('Project created')
    navigate(`/app/p/${project.id}`)
    window.setTimeout(() => setProjectNotice(''), 3500)
  }
  async function signOut() {
    try { await logout(); setMenu(null); navigate('/') }
    catch (reason) { setChatError((reason as Error).message) }
  }

  return <div className={`app-shell br-shell ${collapsed ? 'br-collapsed' : ''} ${mobileOpen ? 'sidebar-open' : ''}`}>
    <header className="br-topbar">
      <button type="button" className="br-mobile-toggle" aria-label="Open navigation" onClick={() => setMobileOpen(true)}><Menu size={22} /></button>
      <Link to="/" className="br-brand"><BrandMark size={28} /><span>BriefReady</span></Link>
      <nav className="br-topnav" aria-label="Main navigation">
        <NavLink to="/" end className={({ isActive }) => `br-toplink ${isActive ? 'active' : ''}`}><House size={19} />Workspace</NavLink>
        <NavLink to="/under-the-hood" className={({ isActive }) => `br-toplink ${isActive ? 'active' : ''}`}><Wrench size={18} />Under the Hood</NavLink>
        <NavLink to="/about" className={({ isActive }) => `br-toplink ${isActive ? 'active' : ''}`}><Info size={19} />About Us</NavLink>
      </nav>
      <div className="br-toptools">
        <ProductUpdates triggerRef={updatesTrigger} autoOpen={!isInformationPage} />
        <div className="br-dropdown-anchor" ref={notificationRef}>
          <button type="button" className="br-icon-button" aria-label="Notifications" aria-expanded={menu === 'notifications'} onClick={() => setMenu(menu === 'notifications' ? null : 'notifications')}><Bell size={22} /></button>
          {menu === 'notifications' && <div className="br-dropdown br-notifications"><strong>Notifications</strong><div className="br-dropdown-empty"><Bell size={24} /><b>You're all caught up</b><span>No notifications yet.</span></div></div>}
        </div>
        <div className="br-dropdown-anchor" ref={profileRef}>
          <button type="button" className="br-avatar" aria-label="Profile" aria-expanded={menu === 'profile'} onClick={() => setMenu(menu === 'profile' ? null : 'profile')}>{authState.kind === 'user' ? initials : <UserRound size={19} />}</button>
          {menu === 'profile' && <div className="br-dropdown br-profile"><button type="button" onClick={() => { setMenu(null); updatesTrigger.current?.focus(); updatesTrigger.current?.click() }}><Sparkles size={16} />What's New</button>{authState.kind === 'user' ? <><div className="br-profile-summary"><span className="br-avatar">{initials}</span><span><b title={userName}>{userName}</b><small title={authState.user.email}>{authState.user.email}</small></span></div><Link to="/app/settings"><Settings size={16} />Settings</Link><button type="button" onClick={() => void signOut()}><LogOut size={16} />Sign out</button></> : <><strong>Guest user</strong><Link to="/login">Log in</Link><Link to="/signup">Sign up</Link></>}</div>}
        </div>
      </div>
    </header>
    {!isInformationPage && <><div className={`sidebar-scrim ${mobileOpen ? 'open' : ''}`} onClick={() => setMobileOpen(false)} aria-hidden={!mobileOpen} />
    <aside className="sidebar br-sidebar" aria-label="Workspace navigation">
      <div className="br-sidebar-controls"><button type="button" className="br-collapse-control" aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'} onClick={toggleSidebar}>{collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}</button><button type="button" className="br-drawer-close" aria-label="Close navigation" onClick={() => setMobileOpen(false)}><X size={19} /></button></div>
      <div className="br-new-anchor" ref={newRef}><button type="button" className="br-new-project" aria-label="New" aria-expanded={menu === 'new'} title="New" onClick={() => setMenu(menu === 'new' ? null : 'new')}><Plus size={19} /><span>New</span></button>
        {menu === 'new' && <div className="br-dropdown br-new-menu"><button type="button" onClick={openProjectCreate}><Folder size={19} /><span><b>New Project</b><small>Create a project and organise work.</small></span></button><Link to="/app/new" onClick={() => setMenu(null)}><MessageCircle size={19} /><span><b>New Chat</b><small>Analyse a new client request.</small></span></Link></div>}
      </div>
      <section className="br-sidebar-section"><button type="button" className="br-sidebar-heading" aria-expanded={projectsOpen} title="Projects" onClick={() => setProjectsOpen(!projectsOpen)}><span>Projects</span><ChevronDown size={17} className={projectsOpen ? 'open' : ''} /></button>
        {projectsOpen && <div className="br-project-list">{sortedProjects.slice(0, 3).map((item) => { const count = chats.filter((chat) => chat.project_id === item.id).length; return <div key={item.id} className="br-sidebar-item"><NavLink to={`/app/p/${item.id}`} title={item.name} className="br-project-row"><Folder size={19} /><span><strong>{item.name}</strong><small>{count} {count === 1 ? 'chat' : 'chats'} · {relativeTime(projectActivityAt(item, chats))}</small></span></NavLink><button type="button" className="br-row-menu-btn" aria-label={`Actions for project ${item.name}`} onClick={(event) => { event.preventDefault(); event.stopPropagation(); setRowMenu(rowMenu?.kind === 'project' && rowMenu.id === item.id ? null : { kind: 'project', id: item.id, anchor: event.currentTarget }) }}><MoreHorizontal size={15} /></button></div> })}{!loading && sortedProjects.length === 0 && <p className="br-empty-side">No projects yet.</p>}<Link to="/app/projects" className="br-sidebar-view-all">View all projects <ArrowRight size={14} /></Link></div>}
      </section>
      <section className="br-sidebar-section br-recent-section"><button type="button" className="br-sidebar-heading" aria-expanded={chatsOpen} title="Recent chats" onClick={() => setChatsOpen(!chatsOpen)}><span>Recent Chats</span><ChevronDown size={17} className={chatsOpen ? 'open' : ''} /></button>
        {chatsOpen && <div className="br-recent-list">{chats.slice(0, visibleChats).map((item, index) => <div key={item.id} className="br-sidebar-item"><Link to={item.project_id ? `/app/p/${item.project_id}/c/${item.id}` : `/app/c/${item.id}`} title={item.title} className={`br-recent-row ${index >= visibleChats - 10 && visibleChats > 10 ? 'br-revealed' : ''}`}><MessageCircle size={18} /><span>{item.title}</span></Link><button type="button" className="br-row-menu-btn" aria-label={`Actions for chat ${item.title}`} onClick={(event) => { event.preventDefault(); event.stopPropagation(); setRowMenu(rowMenu?.kind === 'chat' && rowMenu.id === item.id ? null : { kind: 'chat', id: item.id, anchor: event.currentTarget }) }}><MoreHorizontal size={14} /></button></div>)}{!loading && chats.length === 0 && <p className="br-empty-side">No chats yet.</p>}{visibleChats < chats.length && <button type="button" className="br-sidebar-view-all" onClick={() => setVisibleChats((count) => count + 10)}>Load more</button>}<Link to="/app/chats" className="br-sidebar-view-all">View all chats <ArrowRight size={14} /></Link></div>}
      </section>
    </aside></>}
    <main className={`main-content br-main ${isInformationPage ? 'br-information-main' : ''}`}>
      {migrationError && <div role="status" className="migration-banner">{migrationError}<button type="button" aria-label="Dismiss migration notice" onClick={dismissMigrationError}><X size={14} /></button></div>}
      {chatError && <div role="alert" className="message-banner error-banner br-shell-error">{chatError}<button type="button" aria-label="Dismiss error" onClick={() => setChatError('')}><X size={14} /></button></div>}
      <Outlet context={{ projects: sortedProjects, chats, loading, error: projectsError || chatError, openProjectCreate, refreshWorkspace } satisfies WorkspaceContext} />
    </main>
    {rowMenu && (
      <FloatingMenu anchor={rowMenu.anchor} onClose={() => setRowMenu(null)} className="project-action-menu">
        <button
          type="button"
          className="danger"
          onClick={() => {
            if (rowMenu.kind === 'project') {
              const target = sortedProjects.find((p) => p.id === rowMenu.id)
              if (target) setDeleteTarget({ kind: 'project', id: target.id, name: target.name })
            } else {
              const target = chats.find((c) => c.id === rowMenu.id)
              if (target) setDeleteTarget({ kind: 'chat', id: target.id, projectId: target.project_id ?? 'standalone', title: target.title })
            }
            setRowMenu(null)
          }}
        >
          {rowMenu.kind === 'project' ? 'Delete project' : 'Delete chat'}
        </button>
      </FloatingMenu>
    )}
    {deleteTarget && (
      <Modal
        open={Boolean(deleteTarget)}
        title={deleteTarget.kind === 'project' ? 'Delete project?' : 'Delete chat?'}
        onClose={() => { if (!deleting) setDeleteTarget(null) }}
      >
        <p style={{ margin: '0 0 16px', fontSize: 14, color: 'var(--color-muted)' }}>
          {deleteTarget.kind === 'project'
            ? <>This will permanently delete project <strong>{deleteTarget.name}</strong> and all of its chats and analyses.</>
            : <>This will permanently delete chat <strong>{deleteTarget.title}</strong> and its analyses.</>}
        </p>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
          <button type="button" className="secondary-button" disabled={deleting} onClick={() => setDeleteTarget(null)}>Cancel</button>
          <button
            type="button"
            className="primary-button"
            style={{ background: '#dc2626' }}
            disabled={deleting}
            onClick={() => {
              void (async () => {
                setDeleting(true)
                try {
                  if (deleteTarget.kind === 'project') {
                    await api.deleteProject(deleteTarget.id)
                    if (location.pathname.startsWith(`/app/p/${deleteTarget.id}`)) navigate('/app/projects')
                    setProjectNotice('Project deleted')
                  } else {
                    await api.deleteChat(deleteTarget.projectId, deleteTarget.id)
                    if (location.pathname.includes(`/c/${deleteTarget.id}`)) {
                      navigate(deleteTarget.projectId !== 'standalone' ? `/app/p/${deleteTarget.projectId}` : '/app/new')
                    }
                    setProjectNotice('Chat deleted')
                  }
                  refreshWorkspace()
                  setDeleteTarget(null)
                } catch (reason) {
                  setChatError((reason as Error).message)
                } finally {
                  setDeleting(false)
                }
              })()
            }}
          >
            {deleting ? 'Deleting…' : deleteTarget.kind === 'project' ? 'Delete project' : 'Delete chat'}
          </button>
        </div>
      </Modal>
    )}
    {createOpen && <CreateProjectModal onCreate={createProject} onClose={() => setCreateOpen(false)} />}
    {projectNotice && <div className="create-project-toast" role="status">{projectNotice}</div>}
  </div>
}
