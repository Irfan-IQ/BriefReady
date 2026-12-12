import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Plus, FolderKanban, Mail, Sparkles } from 'lucide-react'
import { isMockMode } from '../lib/api'
import { useApi, useProjects } from '../lib/hooks'

export function Dashboard() {
  const api = useApi()
  const { data: projects, error, loading, reload } = useProjects()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!name.trim()) return
    setBusy(true)
    try { await api.createProject(name); setName(''); reload() }
    finally { setBusy(false) }
  }

  return (
    <div className="content-wrap">
      <header className="dashboard-header">
        <div>
          <h1 className="page-title">Projects</h1>
          <p className="page-sub">One project per client. One chat per conversation. One analysis per request.</p>
        </div>
        <div className="dashboard-chips">
          <span className="status-chip"><Mail size={12} aria-hidden /> {isMockMode ? 'Gmail disabled (mock mode)' : 'Gmail: check in a project'}</span>
          {isMockMode && <span className="status-chip warm"><Sparkles size={12} aria-hidden /> Sample mode</span>}
        </div>
      </header>

      <section className="dashboard-create card">
        <form onSubmit={create} className="create-row" aria-label="Create project">
          <label htmlFor="new-project-name">New project</label>
          <input id="new-project-name" value={name} onChange={(event) => setName(event.target.value)} placeholder="Client or project name" maxLength={120} />
          <button type="submit" className="primary-button" disabled={busy || !name.trim()}><Plus size={14} /> Create</button>
        </form>
      </section>

      {error && <div role="alert" className="message-banner error-banner">{error}</div>}

      {loading && !projects ? (
        <div className="loading-card"><span className="button-spinner" /> Loading projects…</div>
      ) : projects && projects.length === 0 ? (
        <div className="empty-card">
          <h3>No projects yet</h3>
          <p>Create one above to start organising client requests.</p>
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
    </div>
  )
}
