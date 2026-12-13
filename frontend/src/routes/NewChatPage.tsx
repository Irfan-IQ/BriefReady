import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useOutletContext } from 'react-router-dom'
import { ChevronRight, Folder, Search, X } from 'lucide-react'
import { ChatComposer, type ChatComposerHandle } from '../components/ChatComposer'
import { CreateProjectModal } from '../components/CreateProjectModal'
import { useApi } from '../lib/hooks'
import { projectActivityAt, relativeTime, type WorkspaceContext } from '../layout/workspaceContext'
import type { Project, ProjectCreate } from '../types/api'

export function NewChatPage() {
  const api = useApi()
  const { projects, chats, refreshWorkspace } = useOutletContext<WorkspaceContext>()
  const [fetchedProjects, setFetchedProjects] = useState<Project[] | null>(null)
  const [selected, setSelected] = useState<Project | null>(null)
  const [choosing, setChoosing] = useState(false)
  const [creating, setCreating] = useState(false)
  const [search, setSearch] = useState('')
  const [loadError, setLoadError] = useState('')
  const [loading, setLoading] = useState(false)
  const composer = useRef<ChatComposerHandle>(null)
  const closeChooser = useCallback(() => setChoosing(false), [])

  const available = fetchedProjects ?? projects

  const filtered = useMemo(() => [...available]
    .filter((project) => `${project.name} ${project.client_name ?? ''}`.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()))
    .sort((a, b) => Date.parse(projectActivityAt(b, chats)) - Date.parse(projectActivityAt(a, chats))), [available, chats, search])

  async function openChooser() {
    setSearch('')
    setLoadError('')
    setChoosing(true)
    setLoading(true)
    try { setFetchedProjects(await api.listProjects()) }
    catch (reason) { setLoadError((reason as Error).message || 'Could not load projects.') }
    finally { setLoading(false) }
  }

  async function createProject(input: ProjectCreate) {
    const project = await api.createProject(input)
    setFetchedProjects((items) => [project, ...(items ?? projects)])
    setSelected(project)
    refreshWorkspace()
    window.requestAnimationFrame(() => composer.current?.focus())
  }

  function chooseProject(project: Project) {
    setSelected(project)
    setChoosing(false)
    window.requestAnimationFrame(() => composer.current?.focus())
  }

  return <div className="br-new-chat-page">
    <div className="br-new-chat-content">
      <h1>Start a new chat</h1>
      <p className="br-new-chat-subtitle">{selected ? `Your new chat will be saved to ${selected.name} and use its shared context.` : "Start with a client request. We'll automatically create a project to keep your briefs, conversations and requirements organised."}</p>
      <ChatComposer ref={composer} scope={selected ? { kind: 'project', projectId: selected.id } : { kind: 'home' }} selectedProject={selected} defaultProjectType={selected?.project_type} onChooseProject={() => void openChooser()} onRemoveProject={() => { setSelected(null); composer.current?.focus() }} onAfterSubmit={refreshWorkspace} compact />
      {!selected && <section className="br-choose-intro"><div><h2>Already working on a project?</h2><p>Keep your new conversation connected to its existing context.</p></div><button type="button" onClick={() => void openChooser()}><Folder size={17} />Choose a Project<ChevronRight size={16} /></button></section>}
    </div>
    {choosing && <ProjectChooser projects={filtered} chats={chats} search={search} onSearch={setSearch} loading={loading} error={loadError} onRetry={() => void openChooser()} onSelect={chooseProject} onClose={closeChooser} onCreate={() => { setChoosing(false); setCreating(true) }} />}
    {creating && <CreateProjectModal onCreate={createProject} onClose={() => { setCreating(false); window.requestAnimationFrame(() => composer.current?.focus()) }} />}
  </div>
}

function ProjectChooser({ projects, chats, search, onSearch, loading, error, onRetry, onSelect, onClose, onCreate }: {
  projects: Project[]
  chats: WorkspaceContext['chats']
  search: string
  onSearch: (value: string) => void
  loading: boolean
  error: string
  onRetry: () => void
  onSelect: (project: Project) => void
  onClose: () => void
  onCreate: () => void
}) {
  const dialog = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const [closing, setClosing] = useState(false)
  const closeTimer = useRef<number | null>(null)
  const finish = useCallback((action: () => void) => {
    if (closeTimer.current !== null) return
    setClosing(true)
    closeTimer.current = window.setTimeout(action, 220)
  }, [])
  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    const previousFocus = document.activeElement as HTMLElement | null
    document.body.style.overflow = 'hidden'
    input.current?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') finish(onClose)
      if (event.key !== 'Tab' || !dialog.current) return
      const controls = Array.from(dialog.current.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)'))
      if (!controls.length) return
      const current = controls.indexOf(document.activeElement as HTMLElement)
      if (event.shiftKey && current <= 0) { event.preventDefault(); controls.at(-1)?.focus() }
      else if (!event.shiftKey && current === controls.length - 1) { event.preventDefault(); controls[0].focus() }
    }
    document.addEventListener('keydown', onKey)
    return () => { if (closeTimer.current !== null) window.clearTimeout(closeTimer.current); document.body.style.overflow = oldOverflow; document.removeEventListener('keydown', onKey); previousFocus?.focus() }
  }, [onClose, finish])

  return <div className={`create-project-backdrop br-choose-backdrop ${closing ? 'is-closing' : ''}`} onMouseDown={(event) => { if (event.target === event.currentTarget) finish(onClose) }}>
    <div ref={dialog} className="create-project-dialog br-choose-dialog" role="dialog" aria-modal="true" aria-labelledby="choose-project-title" aria-describedby="choose-project-description">
      <header className="create-project-head"><div><h2 id="choose-project-title">Choose a Project</h2><p id="choose-project-description">Select a project to keep your new chat connected to its existing context and conversations.</p></div><button type="button" className="create-project-close" aria-label="Close" onClick={() => finish(onClose)}><X size={19} /></button></header>
      <div className="br-choose-body"><label className="br-choose-search"><Search size={17} /><input ref={input} type="search" placeholder="Search your projects..." aria-label="Search your projects" value={search} onChange={(event) => onSearch(event.target.value)} /></label>
        <div className="br-choose-list">{loading ? <p className="br-choose-state">Loading projects...</p> : error ? <div className="br-choose-state" role="alert">{error}<button type="button" onClick={onRetry}>Try again</button></div> : projects.length ? projects.map((project) => { const count = chats.filter((chat) => chat.project_id === project.id).length; return <button type="button" className="br-choose-row" key={project.id} onClick={() => finish(() => onSelect(project))}><span className="br-choose-folder"><Folder size={19} /></span><span className="br-choose-copy"><strong>{project.name}</strong><small>{count} {count === 1 ? 'chat' : 'chats'} · Updated {relativeTime(projectActivityAt(project, chats))}{project.client_name ? ` · ${project.client_name}` : project.project_type && project.project_type !== 'unknown' ? ` · ${project.project_type}` : ''}</small></span></button> }) : search ? <p className="br-choose-state">No matching projects found.</p> : <div className="br-choose-state"><strong>No projects yet</strong><p>Create a project to organise your client requests and conversations in one place.</p><button type="button" className="primary-button" onClick={() => finish(onCreate)}>Create a Project</button></div>}</div>
      </div>
      <footer className="create-project-footer"><button type="button" className="create-project-cancel" onClick={() => finish(onClose)}>Cancel</button></footer>
    </div>
  </div>
}
