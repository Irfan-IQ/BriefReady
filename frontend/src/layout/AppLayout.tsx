import { useMemo, useState } from 'react'
import { Link, NavLink, Outlet, useLocation, useParams } from 'react-router-dom'
import { FolderKanban, MessageSquare, Mail, Plus, Menu, X } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useApi, useChats, useProjects } from '../lib/hooks'

export function AppLayout() {
  const api = useApi()
  const { projectId, chatId } = useParams()
  const location = useLocation()
  const { data: projects, reload: reloadProjects } = useProjects()
  const { data: chats, reload: reloadChats } = useChats(projectId)
  const [projectName, setProjectName] = useState('')
  const [chatTitle, setChatTitle] = useState('')
  const [busy, setBusy] = useState('')
  const [mobileOpen, setMobileOpen] = useState(false)
  const [lastPath, setLastPath] = useState(location.pathname)

  if (location.pathname !== lastPath) {
    setLastPath(location.pathname)
    if (mobileOpen) setMobileOpen(false)
  }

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

        <div className="sidebar-footer">
          <Mail size={12} aria-hidden />
          <span>{isMockMode ? 'Offline sample mode' : 'Connected to API'}</span>
        </div>
      </aside>

      <main className="main-content">
        {isMockMode && (
          <div role="status" className="sample-banner">
            <strong>Sample mode.</strong>
            <span>Data lives in this browser only. The prefilled bakery request has a full example analysis; new text is analysed locally with no fabricated findings.</span>
          </div>
        )}
        <Outlet />
      </main>
    </div>
  )
}
