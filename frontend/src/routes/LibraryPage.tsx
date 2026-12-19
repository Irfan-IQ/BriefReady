import { useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router-dom'
import { ArrowRight, Folder, MessageCircle, MoreHorizontal, Plus, Search, SlidersHorizontal } from 'lucide-react'
import { useApi } from '../lib/hooks'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { FloatingMenu } from '../components/FloatingMenu'
import { projectActivityAt, relativeTime, type WorkspaceContext } from '../layout/workspaceContext'
import type { Chat, Project } from '../types/api'

type Kind = 'projects' | 'chats'
type Sort = 'updated' | 'created' | 'oldest' | 'az' | 'za'

const projectSorts: { value: Sort; label: string }[] = [
  { value: 'updated', label: 'Recently updated' }, { value: 'created', label: 'Recently created' },
  { value: 'oldest', label: 'Oldest first' }, { value: 'az', label: 'Name A–Z' }, { value: 'za', label: 'Name Z–A' },
]

export function LibraryPage({ kind }: { kind: Kind }) {
  const api = useApi()
  const { projects, chats, loading, error, openProjectCreate, refreshWorkspace } = useOutletContext<WorkspaceContext>()
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<Sort>('updated')
  const [visible, setVisible] = useState(20)
  const [openMenu, setOpenMenu] = useState<string | null>(null)
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)
  const [actionError, setActionError] = useState('')
  const [pendingDelete, setPendingDelete] = useState<Project | Chat | null>(null)

  const projectNames = useMemo(() => new Map(projects.map((project) => [project.id, project.name])), [projects])
  const items = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase()
    const source = kind === 'projects'
      ? projects.filter((item) => `${item.name} ${item.client_name ?? ''}`.toLocaleLowerCase().includes(needle))
      : chats.filter((item) => `${item.title} ${item.project_id ? projectNames.get(item.project_id) ?? '' : 'Standalone'}`.toLocaleLowerCase().includes(needle))
    return [...source].sort((a, b) => {
      if (sort === 'updated') return Date.parse(kind === 'projects' ? projectActivityAt(b as Project, chats) : b.updated_at) - Date.parse(kind === 'projects' ? projectActivityAt(a as Project, chats) : a.updated_at)
      if (sort === 'created') return Date.parse(b.created_at) - Date.parse(a.created_at)
      if (sort === 'oldest') return Date.parse(a.created_at) - Date.parse(b.created_at)
      const first = 'name' in a ? a.name : a.title
      const second = 'name' in b ? b.name : b.title
      return sort === 'az' ? first.localeCompare(second) : second.localeCompare(first)
    })
  }, [kind, projects, chats, projectNames, query, sort])

  async function rename(item: Project | Chat) {
    setOpenMenu(null)
    const current = 'name' in item ? item.name : item.title
    const value = window.prompt(`Rename ${kind === 'projects' ? 'project' : 'chat'}`, current)?.trim()
    if (!value || value === current) return
    try {
      if ('name' in item) await api.renameProject(item.id, value)
      else await api.renameChat(item.project_id ?? 'standalone', item.id, value)
      setActionError(''); refreshWorkspace()
    } catch (reason) { setActionError((reason as Error).message) }
  }

  function remove(item: Project | Chat) {
    setOpenMenu(null)
    setPendingDelete(item)
  }
  async function confirmDelete() {
    const item = pendingDelete
    if (!item) return
    try {
      if ('name' in item) await api.deleteProject(item.id)
      else await api.deleteChat(item.project_id ?? 'standalone', item.id)
      setActionError(''); refreshWorkspace()
    } catch (reason) { setActionError((reason as Error).message) }
    finally { setPendingDelete(null) }
  }

  const title = kind === 'projects' ? 'Projects' : 'Chats'
  return <div className="br-library">
    <header className="br-library-header"><div><h1>{title}</h1><p>{kind === 'projects' ? 'Browse your project workspaces.' : 'Find a conversation across your projects.'}</p></div>
      <div className="br-library-tools"><label className="br-library-search"><Search size={18} /><input aria-label={`Search ${title.toLowerCase()}`} placeholder={`Search ${title.toLowerCase()}...`} value={query} onChange={(event) => { setQuery(event.target.value); setVisible(20) }} /></label>
        <label className="br-library-sort"><SlidersHorizontal size={17} /><span className="sr-only">Sort {title.toLowerCase()}</span><select aria-label={`Sort ${title.toLowerCase()}`} value={sort} onChange={(event) => setSort(event.target.value as Sort)}>{projectSorts.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}</select></label>
        {kind === 'projects' ? <button type="button" className="br-library-create" onClick={openProjectCreate}><Plus size={17} />New Project</button> : <Link className="br-library-create" to="/app/new"><Plus size={17} />New Chat</Link>}</div>
    </header>
    {(error || actionError) && <div role="alert" className="message-banner error-banner">{actionError || error}</div>}
    {loading && <div className="loading-card"><span className="button-spinner" /> Loading {title.toLowerCase()}…</div>}
    {!loading && !error && items.length === 0 && <div className="br-library-empty"><strong>{query ? `No matching ${title.toLowerCase()}` : `No ${title.toLowerCase()} yet`}</strong><p>{query ? 'Try another search.' : kind === 'projects' ? 'Create a project to organise your work.' : 'Start a chat to analyse a client request.'}</p></div>}
    {!loading && <div className={kind === 'projects' ? 'br-library-grid' : 'br-library-list'}>{items.slice(0, visible).map((item) => {
      const project = kind === 'projects' ? item as Project : null
      const chat = kind === 'chats' ? item as Chat : null
      const path = project ? `/app/p/${project.id}` : chat!.project_id ? `/app/p/${chat!.project_id}/c/${chat!.id}` : `/app/c/${chat!.id}`
      const name = project?.name ?? chat!.title
      const count = project ? chats.filter((entry) => entry.project_id === project.id).length : 0
      return <article className="br-library-card" key={item.id}>
        <Link to={path} className="br-library-card-link" title={name}><span className={`br-library-icon ${chat ? 'chat' : ''}`}>{project ? <Folder size={24} /> : <MessageCircle size={22} />}</span><span className="br-library-card-copy"><strong>{name}</strong><small>{project ? `${count} ${count === 1 ? 'chat' : 'chats'}` : chat!.project_id ? projectNames.get(chat!.project_id) ?? 'Project' : 'Standalone'} · Updated {relativeTime(project ? projectActivityAt(project, chats) : item.updated_at)}</small>{project && (project.client_name || project.project_type || project.deadline) && <span className="br-library-meta">{[project.client_name, project.project_type && project.project_type !== 'unknown' ? project.project_type : null, project.deadline ? `Due ${project.deadline}` : null].filter(Boolean).join(' · ')}</span>}</span></Link>
        <div className="br-library-menu"><button type="button" aria-label={`Actions for ${name}`} aria-expanded={openMenu === item.id} title={`Actions for ${name}`} onClick={(event) => { setMenuAnchor(event.currentTarget); setOpenMenu(openMenu === item.id ? null : item.id) }}><MoreHorizontal size={20} /></button>{openMenu === item.id && menuAnchor && <FloatingMenu anchor={menuAnchor} onClose={() => setOpenMenu(null)} className="br-library-popup"><Link to={path} onClick={() => setOpenMenu(null)}>Open <ArrowRight size={14} /></Link><button type="button" onClick={() => void rename(item)}>Rename</button><button type="button" className="danger" onClick={() => void remove(item)}>Delete</button></FloatingMenu>}</div>
      </article>
    })}</div>}
    {visible < items.length && <button type="button" className="br-library-load" onClick={() => setVisible((value) => value + 20)}>Load more</button>}
    {pendingDelete && (() => {
      const isProject = 'name' in pendingDelete
      const label = isProject ? pendingDelete.name : pendingDelete.title
      return <ConfirmDialog
        title={isProject ? 'Delete project?' : 'Delete chat?'}
        description={<>This will permanently delete <strong>{label}</strong>, including its {isProject ? 'chats and analyses' : 'analyses'}.</>}
        confirmLabel={isProject ? 'Delete project' : 'Delete chat'}
        cancelLabel={isProject ? 'Keep project' : 'Keep chat'}
        onClose={() => setPendingDelete(null)}
        onConfirm={confirmDelete}
      />
    })()}
  </div>
}
