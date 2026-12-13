import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { FolderKanban, Mail, Sparkles, X, Plus } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useApi, useFocusComposerShortcut, useProjects } from '../lib/hooks'
import { ChatComposer, type ChatComposerHandle } from '../components/ChatComposer'

const GUEST_BANNER_DISMISSED_KEY = 'briefready:ui:guest_banner_dismissed'

export function Dashboard() {
  const api = useApi()
  const { state: authState } = useAuth()
  const { data: projects, error, loading, reload } = useProjects()
  const [guestBannerDismissed, setGuestBannerDismissed] = useState(() => {
    try {
      return localStorage.getItem(GUEST_BANNER_DISMISSED_KEY) === '1'
    } catch {
      return false
    }
  })
  const [emptyOpen, setEmptyOpen] = useState(false)
  const [emptyName, setEmptyName] = useState('')
  const [emptyBusy, setEmptyBusy] = useState(false)
  const [emptyError, setEmptyError] = useState('')
  const composerRef = useRef<ChatComposerHandle>(null)
  useFocusComposerShortcut(composerRef)

  function dismissGuestBanner() {
    setGuestBannerDismissed(true)
    try {
      localStorage.setItem(GUEST_BANNER_DISMISSED_KEY, '1')
    } catch {
      // Ignore storage quota / privacy errors on banner flag.
    }
  }

  async function createEmpty(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!emptyName.trim()) return
    setEmptyBusy(true)
    setEmptyError('')
    try {
      await api.createProject(emptyName)
      setEmptyName('')
      setEmptyOpen(false)
      reload()
    } catch (reason) {
      setEmptyError((reason as Error).message)
    } finally {
      setEmptyBusy(false)
    }
  }

  return (
    <div className="content-wrap">
      <header className="dashboard-header">
        <div>
          <h1 className="page-title">Home</h1>
          <p className="page-sub">Paste a client message to start a new analysis — a project and chat are created automatically.</p>
        </div>
        <div className="dashboard-chips">
          <span className="status-chip"><Mail size={12} aria-hidden /> {isMockMode ? 'Gmail disabled (mock mode)' : 'Gmail: check in a project'}</span>
          {isMockMode && <span className="status-chip warm"><Sparkles size={12} aria-hidden /> Sample mode</span>}
        </div>
      </header>

      {!isMockMode && authState.kind === 'guest' && !guestBannerDismissed && (
        <div role="status" className="guest-banner">
          <span>
            You&apos;re using BriefReady as a guest. Projects live in this browser until you{' '}
            <Link to="/signup">create an account</Link>.
          </span>
          <button
            type="button"
            className="guest-banner-close"
            aria-label="Dismiss guest notice"
            onClick={dismissGuestBanner}
          >
            <X size={14} aria-hidden />
          </button>
        </div>
      )}

      <ChatComposer ref={composerRef} scope={{ kind: 'home' }} />

      {error && <div role="alert" className="message-banner error-banner">{error}</div>}

      <section className="recent-projects-section">
        <div className="section-heading recent-projects-head">
          <h3>Recent projects</h3>
          <button type="button" className="ghost-button" onClick={() => setEmptyOpen(true)}>
            <Plus size={13} aria-hidden /> New empty project
          </button>
        </div>
        {loading && !projects ? (
          <div className="loading-card"><span className="button-spinner" /> Loading projects…</div>
        ) : projects && projects.length === 0 ? (
          <div className="empty-card">
            <h3>No projects yet</h3>
            <p>Paste a client message above to create your first one.</p>
          </div>
        ) : (
          <ul className="project-grid">
            {projects?.map((project) => (
              <li key={project.id}>
                <Link to={`/app/p/${project.id}`} className="project-card">
                  <FolderKanban size={18} className="project-card-icon" aria-hidden />
                  <div className="project-card-body">
                    <strong>{project.name}</strong>
                    <small>Open project →</small>
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      {emptyOpen && (
        <div role="dialog" aria-modal="true" aria-label="New empty project" className="modal-backdrop" onClick={() => setEmptyOpen(false)}>
          <div className="modal-card card" onClick={(event) => event.stopPropagation()}>
            <div className="modal-head">
              <h3>New empty project</h3>
              <button type="button" className="icon-button" aria-label="Close" onClick={() => setEmptyOpen(false)}>
                <X size={14} aria-hidden />
              </button>
            </div>
            <form onSubmit={createEmpty} className="create-row">
              <label htmlFor="empty-project-name">Project name</label>
              <input
                id="empty-project-name"
                value={emptyName}
                onChange={(event) => setEmptyName(event.target.value)}
                placeholder="Client or project name"
                maxLength={120}
                autoFocus
              />
              <button type="submit" className="primary-button" disabled={emptyBusy || !emptyName.trim()}>
                {emptyBusy ? 'Creating…' : 'Create'}
              </button>
            </form>
            {emptyError && <div role="alert" className="message-banner error-banner inline">{emptyError}</div>}
            <p className="muted-note">A project with no chats. You can paste a message inside it to start one.</p>
          </div>
        </div>
      )}
    </div>
  )
}
