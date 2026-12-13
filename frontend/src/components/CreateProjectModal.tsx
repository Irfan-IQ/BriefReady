import { useEffect, useRef, useState } from 'react'
import { CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, FileText, UploadCloud, X } from 'lucide-react'
import type { ProjectCreate } from '../types/api'

type ProjectType = NonNullable<ProjectCreate['project_type']>
const TYPES: ProjectType[] = ['software', 'hardware', 'unknown', 'other']
const MAX_CONTEXT = 20000
type SelectedFile = { file: File; text: string }

export function CreateProjectModal({ onCreate, onClose }: {
  onCreate: (input: ProjectCreate) => Promise<void>
  onClose: () => void
}) {
  const [name, setName] = useState('')
  const [client, setClient] = useState('')
  const [type, setType] = useState<ProjectType>('unknown')
  const [deadline, setDeadline] = useState('')
  const [files, setFiles] = useState<SelectedFile[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [typeOpen, setTypeOpen] = useState(false)
  const [dateOpen, setDateOpen] = useState(false)
  const [activeType, setActiveType] = useState(2)
  const [month, setMonth] = useState(() => new Date(new Date().getFullYear(), new Date().getMonth(), 1))
  const [closing, setClosing] = useState(false)
  const [discard, setDiscard] = useState(false)
  const dialog = useRef<HTMLDivElement>(null)
  const first = useRef<HTMLInputElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const typeRef = useRef<HTMLDivElement>(null)
  const dateRef = useRef<HTMLDivElement>(null)
  const busyRef = useRef(false)
  const originalFocus = useRef(document.activeElement as HTMLElement | null)

  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    const trigger = originalFocus.current
    document.body.style.overflow = 'hidden'
    const focus = window.setTimeout(() => first.current?.focus(), 80)
    return () => { window.clearTimeout(focus); document.body.style.overflow = oldOverflow; trigger?.focus() }
  }, [])
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        if (discard) setDiscard(false)
        else if (typeOpen || dateOpen) { setTypeOpen(false); setDateOpen(false) }
        else requestClose()
      }
      if (event.key === 'Tab' && dialog.current) {
        const scope = discard ? dialog.current.querySelector('.create-project-confirm') ?? dialog.current : dialog.current
        const controls = Array.from(scope.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), [tabindex="0"]')).filter((item) => item.getClientRects().length)
        if (!controls.length) return
        const current = controls.indexOf(document.activeElement as HTMLElement)
        if (event.shiftKey && current <= 0) { event.preventDefault(); controls.at(-1)?.focus() }
        else if (!event.shiftKey && current === controls.length - 1) { event.preventDefault(); controls[0].focus() }
      }
    }
    document.addEventListener('keydown', handler)
    return () => document.removeEventListener('keydown', handler)
  })
  useEffect(() => {
    const handler = (event: MouseEvent) => {
      if (!typeRef.current?.contains(event.target as Node)) setTypeOpen(false)
      if (!dateRef.current?.contains(event.target as Node)) setDateOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  function requestClose() {
    if (busyRef.current) return
    if (name.trim() || client.trim() || deadline || files.length || type !== 'unknown') { setDiscard(true); return }
    close()
  }
  function close() {
    setClosing(true)
    window.setTimeout(onClose, 260)
  }
  async function addFiles(incoming: FileList | File[]) {
    setError('')
    const accepted = Array.from(incoming)
    if (accepted.some((file) => !/\.(txt|md|markdown|csv)$/i.test(file.name))) { setError('Only .txt, .md, .markdown and .csv files are supported.'); return }
    try {
      const read = await Promise.all(accepted.map(async (file) => ({ file, text: await file.text() })))
      const next = [...files, ...read]
      if (next.reduce((count, item) => count + item.text.length + item.file.name.length + 8, 0) > MAX_CONTEXT) throw new Error('Combined file text exceeds the 20,000 character project context limit.')
      setFiles(next)
    } catch (reason) { setError((reason as Error).message || 'Could not read the selected files.') }
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (!name.trim() || busyRef.current) return
    busyRef.current = true; setBusy(true); setError('')
    try {
      await onCreate({ name: name.trim(), client_name: client.trim() || null, project_type: type, deadline: deadline || null,
        shared_context: files.map(({ file, text }) => `File: ${file.name}\n${text}`).join('\n\n'),
        context_files: files.map(({ file }) => ({ name: file.name, size: file.size })) })
      close()
    } catch (reason) { setError((reason as Error).message || 'Could not create the project. Please try again.') }
    finally { busyRef.current = false; setBusy(false) }
  }
  function typeKey(event: React.KeyboardEvent) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') { event.preventDefault(); setTypeOpen(true); setActiveType((value) => (value + (event.key === 'ArrowDown' ? 1 : 3)) % TYPES.length) }
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); if (typeOpen) { setType(TYPES[activeType]); setTypeOpen(false) } else setTypeOpen(true) }
  }
  const start = new Date(month.getFullYear(), month.getMonth(), 1).getDay()
  const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()
  const dateString = (day: number) => `${month.getFullYear()}-${String(month.getMonth() + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`

  return <div className={`create-project-backdrop ${closing ? 'is-closing' : ''}`} onMouseDown={(event) => { if (event.target === event.currentTarget) requestClose() }}>
    <div className="create-project-dialog" role="dialog" aria-modal="true" aria-labelledby="create-project-title" aria-describedby="create-project-description" ref={dialog}>
      <header className="create-project-head"><div><h2 id="create-project-title">Create a Project</h2><p id="create-project-description">Set up your project and provide context to get more accurate, actionable briefs.</p></div><button type="button" className="create-project-close" aria-label="Close" onClick={requestClose} disabled={busy}><X size={19} /></button></header>
      <form onSubmit={submit} className="create-project-form">
        <div className="create-project-body">
          <div className="create-project-field"><label htmlFor="project-name">Project name</label><input ref={first} id="project-name" maxLength={120} placeholder="e.g. E-commerce Website Redesign" value={name} onChange={(event) => setName(event.target.value)} required /></div>
          <div className="create-project-field"><label htmlFor="project-client">Client name <span>Optional</span></label><input id="project-client" maxLength={120} placeholder="e.g. Acme Technologies" value={client} onChange={(event) => setClient(event.target.value)} /></div>
          <div className="create-project-columns">
            <div className="create-project-field" ref={typeRef}><label id="project-type-label">Project type</label><button type="button" className="create-project-input create-project-select" role="combobox" aria-labelledby="project-type-label" aria-expanded={typeOpen} aria-controls="project-type-options" aria-activedescendant={typeOpen ? `project-type-${activeType}` : undefined} onClick={() => { setTypeOpen(!typeOpen); setDateOpen(false) }} onKeyDown={typeKey}>{type[0].toUpperCase() + type.slice(1)}<ChevronDown size={17} /></button>{typeOpen && <div id="project-type-options" role="listbox" className="create-project-options">{TYPES.map((option, index) => <button key={option} id={`project-type-${index}`} type="button" role="option" aria-selected={type === option} className={activeType === index ? 'active' : ''} onMouseEnter={() => setActiveType(index)} onClick={() => { setType(option); setTypeOpen(false) }}>{option[0].toUpperCase() + option.slice(1)}{type === option && <Check size={15} />}</button>)}</div>}</div>
            <div className="create-project-field" ref={dateRef}><label htmlFor="project-deadline">Project deadline <span>Optional</span></label><div className="create-project-date-input">{!deadline && <span className="create-project-date-placeholder" aria-hidden="true">Select a deadline</span>}<input id="project-deadline" type="date" value={deadline} onChange={(event) => setDeadline(event.target.value)} aria-label="Project deadline" title="Select a deadline" /><button type="button" aria-label="Open calendar" onClick={() => { setDateOpen(!dateOpen); setTypeOpen(false) }}><CalendarDays size={17} /></button></div>{dateOpen && <div className="create-project-calendar"><div className="create-project-calendar-head"><button type="button" aria-label="Previous month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}><ChevronLeft size={17} /></button><strong>{month.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })}</strong><button type="button" aria-label="Next month" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}><ChevronRight size={17} /></button></div><div className="create-project-days">{['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((day, index) => <b key={index}>{day}</b>)}{Array.from({ length: start }, (_, index) => <span key={`empty-${index}`} />)}{Array.from({ length: days }, (_, index) => <button type="button" key={index} className={deadline === dateString(index + 1) ? 'selected' : ''} onClick={() => { setDeadline(dateString(index + 1)); setDateOpen(false) }}>{index + 1}</button>)}</div><button type="button" className="create-project-clear" onClick={() => { setDeadline(''); setDateOpen(false) }}>Clear deadline</button></div>}</div>
          </div>
          <div className="create-project-field"><label>Project context <span>Optional</span></label><p className="create-project-help">Add relevant documents to provide shared context for all chats within this project.</p><div className="create-project-drop" onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); void addFiles(event.dataTransfer.files) }}><UploadCloud size={22} /><strong>Drag and drop files here</strong><button type="button" onClick={() => fileInput.current?.click()}>or browse files</button><small>TXT, Markdown or CSV · 20,000 characters combined</small><input ref={fileInput} type="file" multiple accept=".txt,.md,.markdown,.csv,text/plain,text/markdown,text/csv" hidden onChange={(event) => { if (event.target.files) void addFiles(event.target.files); event.target.value = '' }} /></div>{files.length > 0 && <ul className="create-project-files">{files.map((item, index) => <li key={`${item.file.name}-${index}`}><FileText size={17} /><span title={item.file.name}>{item.file.name}<small>{(item.file.size / 1024).toFixed(1)} KB · Ready</small></span><button type="button" aria-label={`Remove ${item.file.name}`} onClick={() => setFiles(files.filter((_, i) => i !== index))}><X size={16} /></button></li>)}</ul>}</div>
          {error && <p role="alert" className="create-project-error">{error}</p>}
        </div>
        <footer className="create-project-footer"><button type="button" className="create-project-cancel" onClick={requestClose} disabled={busy}>Cancel</button><button type="submit" className="create-project-submit" disabled={!name.trim() || busy}>{busy && <span className="button-spinner" />}{busy ? 'Creating project...' : 'Create Project'}</button></footer>
      </form>
      {discard && <div className="create-project-confirm" role="alertdialog" aria-modal="true" aria-labelledby="discard-title"><div><h3 id="discard-title">Discard this project?</h3><p>Your entered details and selected files will be lost.</p><div><button type="button" autoFocus onClick={() => setDiscard(false)}>Keep editing</button><button type="button" onClick={close}>Discard</button></div></div></div>}
    </div>
  </div>
}
