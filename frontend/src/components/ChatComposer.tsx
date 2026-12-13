import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText, Folder, Mail, FileUp, Mic, Plus, Send, Sparkles, X } from 'lucide-react'
import sample from '../../../shared/fixtures/analysis-full-pipeline.json'
import { isMockMode } from '../lib/api'
import { useApi } from '../lib/auth'
import { useAnalysisLoading } from './analysisLoadingContext'
import type { ClientInput, Project } from '../types/api'

type Source = 'paste' | 'gmail' | 'pdf' | 'voice'

type ComposerScope =
  | { kind: 'home' }
  | { kind: 'project'; projectId: string }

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

export interface ChatComposerHandle {
  focus: () => void
}

export const ChatComposer = forwardRef<ChatComposerHandle, ChatComposerProps>(function ChatComposer(
  { scope, heading, subheading, onAfterSubmit, defaultProjectType, projectName, compact = false, onAddInput, selectedProject, onChooseProject, onRemoveProject },
  ref,
) {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const [source, setSource] = useState<Source>('paste')
  const [requestText, setRequestText] = useState('')
  const [projectTypeOverride, setProjectType] = useState<ClientInput['project_type'] | null>(null)
  const projectType = projectTypeOverride ?? defaultProjectType ?? 'software'
  const [requestToken, setRequestToken] = useState<string>(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const [error, setError] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement | null>(null)

  useImperativeHandle(ref, () => ({
    focus: () => {
      setSource('paste')
      // Defer until textarea is rendered in case the Paste tab is re-mounted.
      requestAnimationFrame(() => textareaRef.current?.focus())
    },
  }), [])

  // Autogrow: resize textarea to fit content between its min and max.
  useLayoutEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    const next = Math.min(Math.max(el.scrollHeight, compact ? 112 : 160), compact ? 360 : 480)
    el.style.height = `${next}px`
  }, [requestText, source, compact])

  // Cmd/Ctrl+Enter submits.
  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
        event.preventDefault()
        el.form?.requestSubmit()
      }
    }
    el.addEventListener('keydown', onKey)
    return () => el.removeEventListener('keydown', onKey)
  }, [source])

  const headline = heading ?? (scope.kind === 'home' ? 'Start a new analysis' : 'New chat in this project')
  const sub = subheading ?? 'Paste a client message, email, or request — a chat is created automatically.'

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!requestText.trim() || busyRef.current) return
    busyRef.current = true
    setBusy(true)
    setError('')
    try {
      if (selectedProject) {
        const available = await api.listProjects()
        if (!available.some((project) => project.id === selectedProject.id)) {
          throw new Error('This project is no longer available. Choose another project or remove the selection.')
        }
      }
      analysisLoading.start()
      const result = await api.quickAnalysis({
        project_id: scope.kind === 'project' ? scope.projectId : null,
        chat_id: null,
        input: { text: requestText, source_id: 'client_request', project_type: projectType },
        request_token: requestToken,
      })
      onAfterSubmit?.()
      const path = `/app/p/${result.project_id}/c/${result.chat_id}/r/${result.run.id}`
      analysisLoading.complete(path)
      navigate(path)
    } catch (reason) {
      setError((reason as Error).message)
      // Rotate token so a failed attempt doesn't replay on the next click
      setRequestToken(crypto.randomUUID())
      setBusy(false)
      busyRef.current = false
      analysisLoading.fail()
    }
  }

  const tabs: { key: Source; label: string; icon: React.ReactNode; disabled?: boolean; soon?: boolean }[] = [
    { key: 'paste', label: 'Paste', icon: <FileText size={14} /> },
    { key: 'gmail', label: 'Gmail', icon: <Mail size={14} />, soon: true, disabled: true },
    { key: 'pdf', label: 'PDF', icon: <FileUp size={14} />, soon: true, disabled: true },
    { key: 'voice', label: 'Voice', icon: <Mic size={14} />, soon: true, disabled: true },
  ]

  return (
    <section className={`composer-shell card ${compact ? 'project-composer' : ''}`} aria-label="Chat composer">
      {!compact && <>
      <header className="composer-header">
        <h2 className="composer-heading">{headline}</h2>
        <p className="composer-sub">{sub}</p>
      </header>

      <div className="intake-tabs" role="tablist" aria-label="Input source">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={source === tab.key}
            disabled={tab.disabled}
            onClick={() => !tab.disabled && setSource(tab.key)}
            className={`intake-tab ${source === tab.key ? 'active' : ''} ${tab.disabled ? 'disabled' : ''}`}
          >
            {tab.icon}
            <span>{tab.label}</span>
            {tab.soon && <em>soon</em>}
          </button>
        ))}
      </div>
      </>}

      {source === 'paste' ? (
        <form onSubmit={submit} className="intake-form">
          <textarea
            ref={textareaRef}
            value={requestText}
            onChange={(event) => setRequestText(event.target.value)}
            placeholder={compact && scope.kind === 'project' && !selectedProject ? `Paste a client request or start a new chat in ${projectName ?? 'this project'}...` : compact ? 'Paste a client request, meeting note or project requirement...' : 'Paste a client email, meeting note, or project request…  (⌘/Ctrl+Enter to submit)'}
            aria-label="Client request text"
            rows={compact ? 3 : 6}
          />
          <div className="intake-actions">
            <div className="intake-actions-left">
              {compact ? <label className="project-composer-type">Project type <select value={projectType} onChange={(event) => setProjectType(event.target.value as ClientInput['project_type'])}><option value="software">Software</option><option value="hardware">Hardware</option><option value="other">Other</option><option value="unknown">Unknown</option></select></label> : <ProjectTypeControl value={projectType} onChange={setProjectType} />}
              {compact && onAddInput && <button type="button" className="project-composer-add" aria-label="Add context file" title="Add a shared context file" onClick={onAddInput}><Plus size={17} /></button>}
              {selectedProject && onChooseProject && onRemoveProject && <span className="composer-project-chip"><button type="button" className="composer-project-name" title={`Change project: ${selectedProject.name}`} onClick={onChooseProject}><Folder size={14} /><span>{selectedProject.name}</span></button><button type="button" className="composer-project-remove" aria-label="Remove selected project" onClick={onRemoveProject}><X size={13} /></button></span>}
              {isMockMode && (
                <button type="button" className="ghost-button" onClick={() => setRequestText(sample.input.text)}>
                  <Sparkles size={13} /> Load sample request
                </button>
              )}
            </div>
            <button type="submit" className="primary-button" disabled={busy || !requestText.trim()}>
              {compact && <Send size={15} aria-hidden />}{busy ? 'Analysing…' : compact ? 'Analyse' : 'Analyse request'}
            </button>
          </div>
          {error && <div role="alert" className="message-banner error-banner inline">{error}</div>}
        </form>
      ) : (
        <ComingSoon
          label={source === 'gmail' ? 'Gmail import' : source === 'pdf' ? 'PDF upload' : 'Voice note'}
          detail={
            source === 'gmail'
              ? 'Gmail import is available inside an existing chat for now.'
              : source === 'pdf'
                ? 'Pipeline supports text today. PDF ingestion is on the roadmap.'
                : 'Transcribe elsewhere and paste for now.'
          }
        />
      )}
    </section>
  )
})

function ProjectTypeControl({
  value,
  onChange,
}: {
  value: ClientInput['project_type']
  onChange: (value: ClientInput['project_type']) => void
}) {
  const options: ClientInput['project_type'][] = ['software', 'hardware', 'other', 'unknown']
  return (
    <div className="segmented" role="radiogroup" aria-label="Project type">
      {options.map((option) => (
        <button
          key={option}
          type="button"
          role="radio"
          aria-checked={value === option}
          className={value === option ? 'active' : ''}
          onClick={() => onChange(option)}
        >
          {option[0].toUpperCase() + option.slice(1)}
        </button>
      ))}
    </div>
  )
}

function ComingSoon({ label, detail }: { label: string; detail: string }) {
  return (
    <div className="coming-soon">
      <strong>{label} — coming soon.</strong>
      <p>{detail}</p>
    </div>
  )
}
