import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useOutletContext, useParams } from 'react-router-dom'
import { CalendarDays, FileText, GitBranch, MessageSquare, MoreHorizontal, Plus, Search, Trash2, X } from 'lucide-react'
import { ChatComposer, type ChatComposerHandle } from '../components/ChatComposer'
import { ConfirmDialog } from '../components/ConfirmDialog'
import { FloatingMenu } from '../components/FloatingMenu'
import { useApi, useChats, useFocusComposerShortcut, useProject } from '../lib/hooks'
import { relativeTime, type WorkspaceContext } from '../layout/workspaceContext'
import type { Chat, Project, ProjectContextFile, ProjectUpdate } from '../types/api'

const MAX_CONTEXT = 20000
function fileBody(context: string, name: string) {
  const marker = `File: ${name}\n`
  const start = context.indexOf(marker)
  if (start < 0) return null
  const from = start + marker.length
  const end = context.indexOf('\n\nFile: ', from)
  return context.slice(from, end < 0 ? undefined : end)
}
function withoutFile(context: string, name: string) {
  const marker = `File: ${name}\n`
  const start = context.indexOf(marker)
  if (start < 0) return context
  const end = context.indexOf('\n\nFile: ', start + marker.length)
  return (context.slice(0, start) + (end < 0 ? '' : context.slice(end + 2))).trim()
}
function dueLabel(value: string) {
  const now = new Date(); now.setHours(0, 0, 0, 0)
  const days = Math.round((new Date(`${value}T00:00:00`).getTime() - now.getTime()) / 86400000)
  return days < 0 ? 'Deadline passed' : days === 0 ? 'Due today' : days === 1 ? 'Due tomorrow' : `Due in ${days} days`
}

type MetadataField = 'client_name' | 'project_type' | 'deadline'
function MetadataMarker({ project, field }: { project: Project; field: MetadataField }) {
  const entry = project.metadata_state?.[field]
  if (!entry || entry.source !== 'inferred' || !project[field] || project[field] === 'unknown') return null
  return <small className="project-metadata-source" title={entry.quote ? `Evidence: ${entry.quote}` : undefined}>Inferred from client request</small>
}
function MetadataSuggestions({ project, onUpdate, onEdit }: { project: Project; onUpdate: (input: ProjectUpdate) => Promise<void>; onEdit: () => void }) {
  const fields: MetadataField[] = ['client_name', 'project_type', 'deadline']
  const [error, setError] = useState('')
  return <>{fields.map((field) => {
    const suggestion = project.metadata_state?.[field]?.suggestion
    if (!suggestion) return null
    const label = field === 'client_name' ? 'Client name' : field === 'project_type' ? 'Project type' : 'Deadline'
    return <div className="project-metadata-suggestion" key={field}><span>Suggested {label.toLowerCase()}: <strong>{suggestion.value}</strong></span><small title={suggestion.quote}>From client request</small><div><button type="button" onClick={() => void onUpdate({ [field]: suggestion.value } as ProjectUpdate).catch((reason: Error) => setError(reason.message))}>Accept</button><button type="button" onClick={() => void onUpdate({ rejected_metadata: [field] }).catch((reason: Error) => setError(reason.message))}>Reject</button><button type="button" onClick={onEdit}>Edit</button></div></div>
  })}{error && <p role="alert" className="message-banner error-banner">{error}</p>}</>
}

export function ProjectOverview() {
  const { projectId } = useParams()
  return <ProjectOverviewInner key={projectId} />
}

function ProjectOverviewInner() {
  const api = useApi()
  const navigate = useNavigate()
  const { projectId } = useParams()
  const { refreshWorkspace } = useOutletContext<WorkspaceContext>()
  const { data: loaded, loading: projectLoading, error: projectError, reload: reloadProject } = useProject(projectId)
  const { data: chats, loading: chatsLoading, error: chatsError, reload: reloadChats } = useChats(projectId)
  const [override, setOverride] = useState<Project | null>(null)
  const [menu, setMenu] = useState<string | null>(null)
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)
  const [editing, setEditing] = useState(false)
  const [renaming, setRenaming] = useState(false)
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false)
  const [chatToDelete, setChatToDelete] = useState<Chat | null>(null)
  const [fileToRemove, setFileToRemove] = useState<ProjectContextFile | null>(null)
  const [detailsOpen, setDetailsOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [visible, setVisible] = useState(20)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [failed, setFailed] = useState<File[]>([])
  const fileInput = useRef<HTMLInputElement>(null)
  const composer = useRef<ChatComposerHandle>(null)
  useFocusComposerShortcut(composer)
  const project = override?.id === projectId ? override : loaded
  const sorted = useMemo(() => [...(chats ?? [])].filter((chat) => chat.project_id === projectId && chat.title.toLocaleLowerCase().includes(search.toLocaleLowerCase())).sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at)), [chats, projectId, search])
  if (!projectId) return null
  async function update(input: ProjectUpdate) {
    if (!projectId) return
    const result = await api.updateProject(projectId, input)
    setOverride(result); reloadProject(); refreshWorkspace(); setError('')
  }
  async function renameProject() {
    setMenu(null)
    setRenaming(true)
  }
  async function deleteProject() {
    setMenu(null)
    setDeleteConfirmOpen(true)
  }
  async function confirmDeleteProject() {
    if (!projectId) return
    try { await api.deleteProject(projectId); refreshWorkspace(); navigate('/app/projects') } catch (reason) { setError((reason as Error).message); setDeleteConfirmOpen(false) }
  }
  async function renameChat(chat: Chat) {
    setMenu(null)
    const title = window.prompt('Rename chat', chat.title)?.trim()
    if (!title || title === chat.title || !projectId) return
    try { await api.renameChat(projectId, chat.id, title); reloadChats(); refreshWorkspace() } catch (reason) { setError((reason as Error).message) }
  }
  async function deleteChat(chat: Chat) {
    setMenu(null)
    setChatToDelete(chat)
  }
  async function confirmDeleteChat() {
    const chat = chatToDelete
    if (!projectId || !chat) return
    try { await api.deleteChat(projectId, chat.id); reloadChats(); refreshWorkspace(); setChatToDelete(null) }
    catch (reason) { setError((reason as Error).message); setChatToDelete(null) }
  }
  async function addFiles(files: File[]) {
    if (!project || !files.length) return
    setUploading(true); setError(''); setFailed([])
    try {
      if (files.some((file) => !/\.(txt|md|markdown|csv)$/i.test(file.name))) throw new Error('Only .txt, .md, .markdown and .csv files are supported.')
      if (files.some((file) => project.context_files?.some((item) => item.name === file.name))) throw new Error('A context file with this name already exists.')
      if (new Set(files.map((file) => file.name)).size !== files.length) throw new Error('Select each context file only once.')
      const contents = await Promise.all(files.map((file) => file.text()))
      const blocks = files.map((file, index) => `File: ${file.name}\n${contents[index]}`).join('\n\n')
      const shared_context = [project.shared_context ?? '', blocks].filter(Boolean).join('\n\n')
      if (shared_context.length > MAX_CONTEXT) throw new Error('Combined file text exceeds the 20,000 character project context limit.')
      await update({ shared_context, context_files: [...(project.context_files ?? []), ...files.map((file) => ({ name: file.name, size: file.size }))] })
    } catch (reason) { setError((reason as Error).message); setFailed(files) }
    finally { setUploading(false); if (fileInput.current) fileInput.current.value = '' }
  }
  function removeFile(file: ProjectContextFile) {
    setFileToRemove(file)
  }
  async function confirmRemoveFile() {
    const file = fileToRemove
    if (!project || !file) return
    try { await update({ context_files: (project.context_files ?? []).filter((item) => item.name !== file.name), shared_context: withoutFile(project.shared_context ?? '', file.name) }); setFileToRemove(null) }
    catch (reason) { setError((reason as Error).message); setFileToRemove(null) }
  }
  function downloadFile(file: ProjectContextFile) {
    const body = fileBody(project?.shared_context ?? '', file.name)
    if (body === null) { setError('The stored text for this file is unavailable.'); return }
    const link = document.createElement('a'); link.href = URL.createObjectURL(new Blob([body], { type: 'text/plain' })); link.download = file.name; link.click(); window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
  return <div className="project-workspace" key={projectId}>
    <nav className="project-breadcrumb" aria-label="Breadcrumb"><Link to="/app/projects">Projects</Link><span>/</span><span className="project-breadcrumb-current">{project?.name ?? 'Project'}</span><div className="project-menu-wrap"><button type="button" className="project-icon-button" aria-label="Project actions" aria-expanded={menu === 'project'} onClick={(event) => { setMenuAnchor(event.currentTarget); setMenu(menu === 'project' ? null : 'project') }}><MoreHorizontal size={18} /></button>{menu === 'project' && menuAnchor && <FloatingMenu anchor={menuAnchor} onClose={() => setMenu(null)} className="project-action-menu"><button onClick={() => { setEditing(true); setMenu(null) }}>Edit project details</button><button onClick={() => void renameProject()}>Rename project</button><button className="danger" onClick={() => void deleteProject()}>Delete project</button></FloatingMenu>}</div></nav>
    {projectLoading && !project && <p className="project-muted">Loading project…</p>}
    {!projectLoading && !project && <p role="alert" className="message-banner error-banner">{projectError || 'Project not found or unavailable.'}</p>}
    {project && <>
      <div className="project-title-line"><h1>{project.name}</h1><button type="button" className="project-details-trigger" onClick={() => setDetailsOpen(true)}>Project Details</button></div>
      <VersionHistoryCard projectId={project.id} />
      {error && <div role="alert" className="message-banner error-banner project-error">{error}<button type="button" aria-label="Dismiss error" onClick={() => setError('')}><X size={14} /></button></div>}
      <div className="project-columns">
        <div className="project-primary">
          <ChatComposer key={projectId} ref={composer} scope={{ kind: 'project', projectId }} projectName={project.name} defaultProjectType={project.project_type} compact onAfterSubmit={() => { reloadChats(); refreshWorkspace() }} />
          <section className="project-chats" aria-labelledby="project-chats-title"><div className="project-section-heading"><h2 id="project-chats-title">Chats</h2>{(chats?.length ?? 0) > 8 && <label className="project-chat-search"><Search size={15} /><input type="search" placeholder="Search chats" aria-label="Search project chats" value={search} onChange={(event) => { setSearch(event.target.value); setVisible(20) }} /></label>}</div>
            {chatsError && <p role="alert" className="message-banner error-banner">{chatsError}</p>}
            {chatsLoading && !chats && <p className="project-muted">Loading chats…</p>}
            {!chatsLoading && chats?.length === 0 && <div className="project-empty"><strong>No chats yet</strong><p>Start your first chat above to turn a client request into a clear, actionable brief.</p></div>}
            {chats && chats.length > 0 && sorted.length === 0 && <p className="project-muted">No chats match your search.</p>}
            <ul className="project-chat-list">{sorted.slice(0, visible).map((chat, index) => <li key={chat.id} style={{ animationDelay: `${Math.min(index, 8) * 35}ms` }}><Link to={`/app/p/${projectId}/c/${chat.id}`} className="project-chat-link"><MessageSquare size={17} /><span title={chat.title}>{chat.title}</span><time dateTime={chat.updated_at}>{relativeTime(chat.updated_at)}</time></Link><div className="project-menu-wrap"><button type="button" className="project-icon-button project-row-menu-button" aria-label={`Actions for ${chat.title}`} aria-expanded={menu === chat.id} onClick={(event) => { setMenuAnchor(event.currentTarget); setMenu(menu === chat.id ? null : chat.id) }}><MoreHorizontal size={17} /></button>{menu === chat.id && menuAnchor && <FloatingMenu anchor={menuAnchor} onClose={() => setMenu(null)} className="project-action-menu"><button onClick={() => void renameChat(chat)}>Rename chat</button><button className="danger" onClick={() => void deleteChat(chat)}>Delete chat</button></FloatingMenu>}</div></li>)}</ul>
            {visible < sorted.length && <button type="button" className="project-load-more" onClick={() => setVisible((count) => count + 20)}>Load more</button>}
          </section>
        </div>
        <aside className={`project-info ${detailsOpen ? 'is-open' : ''}`} aria-label="Project information"><div className="project-info-mobile-head"><strong>Project Details</strong><button type="button" className="project-icon-button" aria-label="Close project details" onClick={() => setDetailsOpen(false)}><X size={20} /></button></div><div className="project-info-inner"><section className="project-info-section"><div className="project-info-heading"><h2>Project Details</h2><button type="button" onClick={() => setEditing(true)}>Edit</button></div><dl><div><dt>Project name</dt><dd>{project.name}</dd></div><div><dt>Client name</dt><dd>{project.client_name || 'Not specified'}<MetadataMarker project={project} field="client_name" /></dd></div><div><dt>Project type</dt><dd>{project.project_type && project.project_type !== 'unknown' ? project.project_type[0].toUpperCase() + project.project_type.slice(1) : 'Not specified'}<MetadataMarker project={project} field="project_type" /></dd></div><div><dt><CalendarDays size={15} /> Deadline</dt><dd>{project.deadline ? <>{new Date(`${project.deadline}T00:00:00`).toLocaleDateString(undefined, { dateStyle: 'medium' })}<small>{dueLabel(project.deadline)}</small></> : 'Not specified'}<MetadataMarker project={project} field="deadline" /></dd></div></dl><MetadataSuggestions project={project} onUpdate={update} onEdit={() => setEditing(true)} /></section>
          <section className="project-info-section project-context-section"><div className="project-info-heading"><h2>Shared Context <span>· {project.context_files?.length ?? 0} {(project.context_files?.length ?? 0) === 1 ? 'file' : 'files'}</span></h2><button type="button" onClick={() => fileInput.current?.click()} disabled={uploading}><Plus size={14} /> Add File</button></div><p>Files added here provide shared context for all chats within this project.</p><input ref={fileInput} className="project-file-input" type="file" accept=".txt,.md,.markdown,.csv" multiple onChange={(event) => void addFiles(Array.from(event.target.files ?? []))} />{uploading && <p role="status" className="project-muted">Reading and saving files…</p>}{failed.length > 0 && <button type="button" className="project-retry" onClick={() => void addFiles(failed)}>Retry failed upload</button>}<ul className="project-file-list">{(project.context_files ?? []).map((file) => <li key={file.name}><FileText size={18} /><button type="button" className="project-file-open" onClick={() => downloadFile(file)} title={`Download ${file.name}`}><strong>{file.name}</strong><small>{file.size < 1024 ? `${file.size} B` : `${(file.size / 1024).toFixed(1)} KB`}</small></button><button type="button" className="project-icon-button" aria-label={`Remove ${file.name}`} title="Remove file" onClick={() => void removeFile(file)}><X size={15} /></button></li>)}</ul>{!(project.context_files?.length) && !uploading && <p className="project-muted">No context files added yet.</p>}</section></div></aside>
      </div>
      {detailsOpen && <div className="project-info-scrim" onClick={() => setDetailsOpen(false)} />}
      {editing && <EditProjectDialog project={project} onClose={() => setEditing(false)} onSave={async (input) => { await update(input); setEditing(false) }} />}
      {renaming && <RenameProjectDialog project={project} onClose={() => setRenaming(false)} onSave={async (name) => { await update({ name }); setRenaming(false) }} />}
      {deleteConfirmOpen && <DeleteProjectDialog projectName={project.name} onClose={() => setDeleteConfirmOpen(false)} onConfirm={() => void confirmDeleteProject()} />}
      {chatToDelete && <ConfirmDialog title="Delete chat?" description={<>This will permanently delete <strong>{chatToDelete.title}</strong>, including its analyses.</>} confirmLabel="Delete chat" cancelLabel="Keep chat" onClose={() => setChatToDelete(null)} onConfirm={confirmDeleteChat} />}
      {fileToRemove && <ConfirmDialog title="Remove file?" description={<>Remove <strong>{fileToRemove.name}</strong> from the shared project context.</>} confirmLabel="Remove file" busyLabel="Removing…" cancelLabel="Keep file" onClose={() => setFileToRemove(null)} onConfirm={confirmRemoveFile} />}
    </>}
  </div>
}

function VersionHistoryCard({ projectId }: { projectId: string }) {
  const api = useApi()
  const [history, setHistory] = useState<import('../types/projectVersions').ProjectVersionHistory | null>(null)
  useEffect(() => { let active = true; api.listProjectVersions(projectId, 20).then((value) => { if (active) setHistory(value) }).catch(() => { if (active) setHistory(null) }); return () => { active = false } }, [api, projectId])
  const latest = history?.items[0]
  return <Link to={`/app/p/${projectId}/versions`} className="project-version-card">
    <span className="project-version-icon"><GitBranch size={19} /></span>
    <span className="project-version-copy"><strong>Version History</strong><small>{latest ? `Latest: v${latest.version_number} · ${history?.items.length}${history?.next_before_version ? '+' : ''} recorded versions` : 'Explore how project scope has changed'}</small></span>
    {latest && <time dateTime={latest.created_at}>{relativeTime(latest.created_at)}</time>}
    <span className="project-version-action">Explore history <span aria-hidden="true">→</span></span>
  </Link>
}

function DeleteProjectDialog({ projectName, onClose, onConfirm }: { projectName: string; onClose: () => void; onConfirm: () => void }) {
  const [busy, setBusy] = useState(false)
  useEffect(() => { const escape = (event: KeyboardEvent) => { if (event.key === 'Escape' && !busy) onClose() }; document.addEventListener('keydown', escape); return () => document.removeEventListener('keydown', escape) }, [busy, onClose])
  function confirm() { setBusy(true); onConfirm() }
  return <div className="project-delete-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}><div className="project-delete-dialog" role="alertdialog" aria-modal="true" aria-labelledby="project-delete-title" aria-describedby="project-delete-description"><div className="project-delete-icon" aria-hidden="true"><Trash2 size={22} /></div><div className="project-delete-copy"><h2 id="project-delete-title">Delete project?</h2><p id="project-delete-description">This will permanently delete <strong>{projectName}</strong>, including its chats and analyses.</p></div><div className="project-delete-actions"><button type="button" onClick={onClose} disabled={busy}>Keep project</button><button type="button" className="project-delete-confirm" onClick={confirm} disabled={busy}>{busy ? 'Deleting…' : 'Delete project'}</button></div></div></div>
}

function RenameProjectDialog({ project, onClose, onSave }: { project: Project; onClose: () => void; onSave: (name: string) => Promise<void> }) {
  const [name, setName] = useState(project.name)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }; document.addEventListener('keydown', escape); return () => document.removeEventListener('keydown', escape) }, [onClose])
  async function submit(event: React.FormEvent) { event.preventDefault(); const value = name.trim(); if (!value || value === project.name) { onClose(); return }; setBusy(true); setError(''); try { await onSave(value) } catch (reason) { setError((reason as Error).message) } finally { setBusy(false) } }
  return <div className="project-rename-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><form className="project-rename-dialog" role="dialog" aria-modal="true" aria-labelledby="project-rename-title" onSubmit={(event) => void submit(event)}><div className="project-edit-head"><h2 id="project-rename-title">Rename project</h2><button type="button" className="project-icon-button" aria-label="Close" onClick={onClose}><X size={18} /></button></div><p className="project-rename-hint">Choose a clear name for this workspace.</p><label>Project name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required autoFocus /></label>{error && <p role="alert" className="message-banner error-banner">{error}</p>}<div className="project-edit-actions"><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary-button" disabled={busy || !name.trim()}>{busy ? 'Saving…' : 'Rename project'}</button></div></form></div>
}

function EditProjectDialog({ project, onClose, onSave }: { project: Project; onClose: () => void; onSave: (input: ProjectUpdate) => Promise<void> }) {
  const [name, setName] = useState(project.name)
  const [client, setClient] = useState(project.client_name ?? '')
  const [type, setType] = useState<NonNullable<Project['project_type']>>(project.project_type ?? 'unknown')
  const [deadline, setDeadline] = useState(project.deadline ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }; document.addEventListener('keydown', escape); return () => document.removeEventListener('keydown', escape) }, [onClose])
  async function submit(event: React.FormEvent) { event.preventDefault(); setBusy(true); setError(''); try { await onSave({ name: name.trim(), ...(client !== (project.client_name ?? '') ? { client_name: client.trim() || null } : {}), ...(type !== (project.project_type ?? 'unknown') ? { project_type: type } : {}), ...(deadline !== (project.deadline ?? '') ? { deadline: deadline || null } : {}) }) } catch (reason) { setError((reason as Error).message) } finally { setBusy(false) } }
  return <div className="project-edit-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><form className="project-edit-dialog" role="dialog" aria-modal="true" aria-labelledby="project-edit-title" onSubmit={(event) => void submit(event)}><div className="project-edit-head"><h2 id="project-edit-title">Edit project details</h2><button type="button" className="project-icon-button" aria-label="Close" onClick={onClose}><X size={18} /></button></div><label>Project name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required autoFocus /></label><label>Client name<input value={client} onChange={(event) => setClient(event.target.value)} maxLength={120} placeholder="Not specified" /></label><label>Project type<select value={type} onChange={(event) => setType(event.target.value as NonNullable<Project['project_type']>)}><option value="unknown">Unknown</option><option value="software">Software</option><option value="hardware">Hardware</option><option value="other">Other</option></select></label><label>Deadline<input type="date" value={deadline} onChange={(event) => setDeadline(event.target.value)} /></label>{error && <p role="alert" className="message-banner error-banner">{error}</p>}<div className="project-edit-actions"><button type="button" onClick={onClose}>Cancel</button><button type="submit" className="primary-button" disabled={busy || !name.trim()}>{busy ? 'Saving…' : 'Save changes'}</button></div></form></div>
}
