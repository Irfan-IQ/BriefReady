import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Plus, FolderKanban } from 'lucide-react'
import { api } from '../lib/api'
import { useProjects } from '../lib/hooks'

export function Dashboard() {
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
      <div className="page-title-row">
        <h1 className="page-title">Projects</h1>
        <form onSubmit={create} className="nav-create-form inline">
          <input aria-label="New project name" value={name} onChange={(event) => setName(event.target.value)} placeholder="New project name" maxLength={120} />
          <button type="submit" className="primary-button" disabled={busy || !name.trim()}><Plus size={14} /> New project</button>
        </form>
      </div>
      {error && <div role="alert" className="message-banner error-banner">{error}</div>}
      {loading && !projects ? <p>Loading…</p> : projects && projects.length === 0 ? (
        <div className="empty-card">
          <h3>No projects yet</h3>
          <p>Create a project to organise client requests and briefs.</p>
        </div>
      ) : (
        <ul className="project-grid">
          {projects?.map((project) => (
            <li key={project.id}>
              <Link to={`/app/p/${project.id}`} className="project-card">
                <FolderKanban size={18} className="project-card-icon" aria-hidden />
                <div>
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
