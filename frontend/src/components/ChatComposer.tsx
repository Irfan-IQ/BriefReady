import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Folder, Paperclip, Send, X } from 'lucide-react'
import { useApi } from '../lib/auth'
import { useAnalysisLoading } from './analysisLoadingContext'
import type { ClientInput, Project } from '../types/api'

type ComposerScope = { kind: 'home' } | { kind: 'project'; projectId: string }
type AttachedFile = { name: string; text: string }
export interface ChatComposerProps {
  scope: ComposerScope
  defaultProjectType?: ClientInput['project_type']
  heading?: string
  subheading?: string
  onAfterSubmit?: () => void
  projectName?: string
  compact?: boolean
  onAddInput?: () => void
  selectedProject?: Project | null
  onChooseProject?: () => void
  onRemoveProject?: () => void
}
export interface ChatComposerHandle { focus: () => void }

export const ChatComposer = forwardRef<ChatComposerHandle, ChatComposerProps>(function ChatComposer(
  { scope, onAfterSubmit, defaultProjectType, selectedProject, onChooseProject, onRemoveProject, compact = false }, ref,
) {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const [requestText, setRequestText] = useState('')
  const [files, setFiles] = useState<AttachedFile[]>([])
  const [requestToken, setRequestToken] = useState(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const [error, setError] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  useImperativeHandle(ref, () => ({ focus: () => textareaRef.current?.focus() }), [])
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (el) { el.style.height = 'auto'; el.style.height = `${Math.min(Math.max(el.scrollHeight, 112), 360)}px` }
  }, [requestText])
  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); el.form?.requestSubmit() }
    }
    el.addEventListener('keydown', onKey)
    return () => el.removeEventListener('keydown', onKey)
  }, [])

  async function addFiles(selected: FileList | null) {
    if (!selected?.length) return
    setError('')
    try {
      const incoming = Array.from(selected)
      if (incoming.some((file) => !/\.(txt|md|markdown|csv)$/i.test(file.name))) throw new Error('Only TXT, Markdown and CSV files are supported.')
      const read = await Promise.all(incoming.map(async (file) => ({ name: file.name, text: await file.text() })))
      const next = [...files, ...read]
      if (next.reduce((length, file) => length + file.text.length + file.name.length + 10, requestText.length) > 20000) throw new Error('Request and attachments must be at most 20,000 characters combined.')
      setFiles(next)
    } catch (reason) { setError((reason as Error).message) }
    finally { if (fileRef.current) fileRef.current.value = '' }
  }
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = [requestText.trim(), ...files.map((file) => `File: ${file.name}\n${file.text}`)].filter(Boolean).join('\n\n')
    if (!text || busyRef.current) return
    busyRef.current = true; setBusy(true); setError('')
    try {
      if (selectedProject) {
        const available = await api.listProjects()
        if (!available.some((project) => project.id === selectedProject.id)) throw new Error('This project is no longer available. Choose another project or remove the selection.')
      }
      analysisLoading.start()
      const result = await api.quickAnalysis({
        project_id: scope.kind === 'project' ? scope.projectId : null,
        chat_id: null,
        input: { text, source_id: 'client_request', project_type: defaultProjectType ?? 'unknown' },
        request_token: requestToken,
      })
      onAfterSubmit?.()
      const path = `/app/p/${result.project_id}/c/${result.chat_id}/r/${result.run.id}`
      analysisLoading.complete(path)
      navigate(path)
    } catch (reason) {
      setError((reason as Error).message)
      setRequestToken(crypto.randomUUID())
      setBusy(false); busyRef.current = false
      analysisLoading.fail()
    }
  }

  return <section className={`composer-shell card ${compact ? 'project-composer' : ''}`} aria-label="Chat composer">
    <form onSubmit={(event) => void submit(event)} className="intake-form">
      <textarea ref={textareaRef} value={requestText} onChange={(event) => setRequestText(event.target.value)} placeholder="Paste a client request or describe the requirements..." aria-label="Client request text" rows={3} />
      {files.length > 0 && <ul className="composer-attachments">{files.map((file, index) => <li key={`${file.name}-${index}`}><Paperclip size={13} /><span>{file.name}</span><button type="button" aria-label={`Remove ${file.name}`} onClick={() => setFiles(files.filter((_, position) => position !== index))}><X size={13} /></button></li>)}</ul>}
      <div className="intake-actions"><div className="intake-actions-left">
        <input ref={fileRef} type="file" accept=".txt,.md,.markdown,.csv" multiple hidden onChange={(event) => void addFiles(event.target.files)} />
        <button type="button" className="composer-add-file" onClick={() => fileRef.current?.click()} disabled={busy}><Paperclip size={16} />Add file</button>
        {selectedProject && onChooseProject && onRemoveProject && <span className="composer-project-chip"><button type="button" className="composer-project-name" title={`Change project: ${selectedProject.name}`} onClick={onChooseProject}><Folder size={14} /><span>{selectedProject.name}</span></button><button type="button" className="composer-project-remove" aria-label="Remove selected project" onClick={onRemoveProject}><X size={13} /></button></span>}
      </div><button type="submit" className="primary-button" disabled={busy || (!requestText.trim() && files.length === 0)}><Send size={15} aria-hidden />{busy ? 'Analysing...' : 'Send'}</button></div>
      {error && <div role="alert" className="message-banner error-banner inline">{error}</div>}
    </form>
  </section>
})
