import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useParams } from 'react-router-dom'
import { FolderKanban, MessageSquare, Mail, Plus, Menu, X, ChevronRight, Settings, LogOut } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useAuth, useGuestMigration } from '../lib/auth'
import { useApi, useChats, useProjects } from '../lib/hooks'

export function AppLayout() {
  const api = useApi()
  const { state: authState, logout } = useAuth()
  const { migrationError, dismissMigrationError } = useGuestMigration()
  const { projectId, chatId } = useParams()
  const location = useLocation()
  const { data: projects, reload: reloadProjects } = useProjects()
  const { data: chats, reload: reloadChats } = useChats(projectId)
  const [projectName, setProjectName] = useState('')
  const [chatTitle, setChatTitle] = useState('')
  const [busy, setBusy] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [profileMenuOpen, setProfileMenuOpen] = useState(false)
  const [lastPath, setLastPath] = useState(location.pathname)
  const profileRef = useRef<HTMLDivElement | null>(null)

  if (location.pathname !== lastPath) {
    setLastPath(location.pathname)
    if (mobileOpen) setMobileOpen(false)
    if (profileMenuOpen) setProfileMenuOpen(false)
  }

  useEffect(() => {
    if (!profileMenuOpen) return
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') setProfileMenuOpen(false)
    }
    function onPointer(event: MouseEvent) {
      if (profileRef.current && !profileRef.current.contains(event.target as Node)) {
        setProfileMenuOpen(false)
      }
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('mousedown', onPointer)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('mousedown', onPointer)
    }
  }, [profileMenuOpen])

  const sortedProjects = useMemo(() => projects ?? [], [projects])
  const sortedChats = useMemo(() => chats ?? [], [chats])

  async function createProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectName.trim()) return
    setBusy('project')
    try { await api.createProject(projectName); setProjectName(''); reloadProjects() }
    finally { setBusy('') }
  }

  async function createChat(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !chatTitle.trim()) return
    setBusy('chat')
    try { await api.createChat(projectId, chatTitle); setChatTitle(''); reloadChats() }
    finally { setBusy('') }
  }

  return (
    <div className={`app-shell ${mobileOpen ? 'sidebar-open' : ''}`}>
      <button
        type="button"
        className="mobile-menu-button"
        aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'}
        aria-expanded={mobileOpen}
        onClick={() => setMobileOpen((value) => !value)}
      >{mobileOpen ? <X size={16} /> : <Menu size={16} />}</button>

      <div className={`sidebar-scrim ${mobileOpen ? 'open' : ''}`} onClick={() => setMobileOpen(false)} aria-hidden={!mobileOpen} />

      <aside className="sidebar" aria-label="Workspace navigation">
        <div className="brand-block">
          <Link to="/" className="wordmark"><span>Brief</span><strong>Ready</strong></Link>
        </div>

        <nav className="workspace-nav">
          <section className="nav-section">
            <div className="nav-heading"><h2>Projects</h2><span>{sortedProjects.length}</span></div>
            {sortedProjects.length === 0 && <p className="nav-empty">No projects yet.</p>}
            <ul className="nav-list">
              {sortedProjects.map((item) => (
                <li key={item.id}>
                  <NavLink
                    to={`/app/p/${item.id}`}
                    className={({ isActive }) => `nav-item ${isActive || projectId === item.id ? 'active' : ''}`}
                  >
                    <FolderKanban size={14} aria-hidden />
                    <span>{item.name}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
            <form onSubmit={createProject} className="nav-create-form">
              <input aria-label="New project name" value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="New project" maxLength={120} />
              <button type="submit" disabled={!!busy || !projectName.trim()} aria-label="Create project"><Plus size={14} /></button>
            </form>
          </section>

          {projectId && (
            <section className="nav-section">
              <div className="nav-heading"><h2>Chats</h2><span>{sortedChats.length}</span></div>
              {sortedChats.length === 0 && <p className="nav-empty">No chats yet.</p>}
              <ul className="nav-list">
                {sortedChats.map((item) => (
                  <li key={item.id}>
                    <NavLink
                      to={`/app/p/${projectId}/c/${item.id}`}
                      className={({ isActive }) => `nav-item ${isActive || chatId === item.id ? 'active' : ''}`}
                    >
                      <MessageSquare size={14} aria-hidden />
                      <span>{item.title}</span>
                    </NavLink>
                  </li>
                ))}
              </ul>
              <form onSubmit={createChat} className="nav-create-form">
                <input aria-label="New conversation title" value={chatTitle} onChange={(event) => setChatTitle(event.target.value)} placeholder="New chat" maxLength={120} />
                <button type="submit" disabled={!!busy || !chatTitle.trim()} aria-label="Create conversation"><Plus size={14} /></button>
              </form>
            </section>
          )}
        </nav>

        {isMockMode ? (
          <div className="sidebar-footer">
            <Mail size={12} aria-hidden />
            <span>Offline sample mode</span>
          </div>
        ) : authState.kind === 'user' ? (
          <div className="sidebar-profile" ref={profileRef}>
            {profileMenuOpen && (
              <div className="profile-menu" role="menu" aria-label="Account menu">
                <Link to="/app/settings" role="menuitem" className="profile-menu-item">
                  <Settings size={13} aria-hidden />
                  <span>Settings</span>
                </Link>
                <button
                  type="button"
                  role="menuitem"
                  className="profile-menu-item"
                  onClick={() => { setProfileMenuOpen(false); void logout() }}
                >
                  <LogOut size={13} aria-hidden />
                  <span>Sign out</span>
                </button>
              </div>
            )}
            <button
              type="button"
              className="profile-trigger"
              aria-haspopup="menu"
              aria-expanded={profileMenuOpen}
              onClick={() => setProfileMenuOpen((open) => !open)}
            >
              <span className="profile-label">{authState.user.display_name || authState.user.email}</span>
              <ChevronRight size={14} className={`profile-chevron ${profileMenuOpen ? 'open' : ''}`} aria-hidden />
            </button>
          </div>
        ) : (
          <div className="guest-footer">
            <p className="guest-footer-copy">Guest session · Data stays in this browser</p>
            <div className="guest-split-buttons">
              <Link to="/login" state={{ from: location.pathname }} className="guest-split-btn">Log in</Link>
              <Link to="/signup" state={{ from: location.pathname }} className="guest-split-btn primary">Sign up</Link>
            </div>
          </div>
        )}
      </aside>

      <main className="main-content">
        {isMockMode && (
          <div role="status" className="sample-banner">
            <strong>Sample mode.</strong>
            <span>Data lives in this browser only. The prefilled bakery request has a full example analysis; new text is analysed locally with no fabricated findings.</span>
          </div>
        )}
        {!isMockMode && migrationError && (
          <div role="status" className="migration-banner">
            <span>{migrationError}</span>
            <button
              type="button"
              className="guest-banner-close"
              aria-label="Dismiss migration notice"
              onClick={dismissMigrationError}
            >
              <X size={14} aria-hidden />
            </button>
          </div>
        )}
        <Outlet />
      </main>
    </div>
  )
}
