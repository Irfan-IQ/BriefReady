import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileText, Mail, FileUp, Mic, Sparkles } from 'lucide-react'
import sample from '../../../shared/fixtures/analysis-full-pipeline.json'
import { isMockMode } from '../lib/api'
import { useApi } from '../lib/auth'
import type { ClientInput } from '../types/api'

type Source = 'paste' | 'gmail' | 'pdf' | 'voice'

type ComposerScope =
  | { kind: 'home' }
  | { kind: 'project'; projectId: string }

export interface ChatComposerProps {
  scope: ComposerScope
  heading?: string
  subheading?: string
  onAfterSubmit?: () => void
}

export interface ChatComposerHandle {
  focus: () => void
}

export const ChatComposer = forwardRef<ChatComposerHandle, ChatComposerProps>(function ChatComposer(
  { scope, heading, subheading, onAfterSubmit },
  ref,
) {
  const api = useApi()
  const navigate = useNavigate()
  const [source, setSource] = useState<Source>('paste')
  const [requestText, setRequestText] = useState('')
  const [projectType, setProjectType] = useState<ClientInput['project_type']>('software')
  const [requestToken, setRequestToken] = useState<string>(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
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
    const next = Math.min(Math.max(el.scrollHeight, 160), 480)
    el.style.height = `${next}px`
  }, [requestText, source])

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
    if (!requestText.trim()) return
    setBusy(true)
    setError('')
    try {
      const result = await api.quickAnalysis({
        project_id: scope.kind === 'project' ? scope.projectId : null,
        chat_id: null,
        input: { text: requestText, source_id: 'client_request', project_type: projectType },
        request_token: requestToken,
      })
      onAfterSubmit?.()
      navigate(`/app/p/${result.project_id}/c/${result.chat_id}/r/${result.run.id}`)
    } catch (reason) {
      setError((reason as Error).message)
      // Rotate token so a failed attempt doesn't replay on the next click
      setRequestToken(crypto.randomUUID())
      setBusy(false)
    }
  }

  const tabs: { key: Source; label: string; icon: React.ReactNode; disabled?: boolean; soon?: boolean }[] = [
    { key: 'paste', label: 'Paste', icon: <FileText size={14} /> },
    { key: 'gmail', label: 'Gmail', icon: <Mail size={14} />, soon: true, disabled: true },
    { key: 'pdf', label: 'PDF', icon: <FileUp size={14} />, soon: true, disabled: true },
    { key: 'voice', label: 'Voice', icon: <Mic size={14} />, soon: true, disabled: true },
  ]

  return (
    <section className="composer-shell card" aria-label="Chat composer">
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

      {source === 'paste' ? (
        <form onSubmit={submit} className="intake-form">
          <textarea
            ref={textareaRef}
            value={requestText}
            onChange={(event) => setRequestText(event.target.value)}
            placeholder="Paste a client email, meeting note, or project request…  (⌘/Ctrl+Enter to submit)"
            aria-label="Client request text"
            rows={6}
          />
          <div className="intake-actions">
            <div className="intake-actions-left">
              <ProjectTypeControl value={projectType} onChange={setProjectType} />
              {isMockMode && (
                <button type="button" className="ghost-button" onClick={() => setRequestText(sample.input.text)}>
                  <Sparkles size={13} /> Load sample request
                </button>
              )}
            </div>
            <button type="submit" className="primary-button" disabled={busy || !requestText.trim()}>
              {busy ? 'Analysing…' : 'Analyse request'}
            </button>
          </div>
          {error && <div role="alert" className="message-banner error-banner inline">{error}</div>}
          {busy && <AnalysingLanes />}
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
  const options: ClientInput['project_type'][] = ['software', 'other', 'unknown']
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
          {option === 'software' ? 'Software' : option === 'other' ? 'Other' : 'Unknown'}
        </button>
      ))}
    </div>
  )
}

function AnalysingLanes() {
  return (
    <div className="analysing" role="status" aria-live="polite">
      <span className="analysing-label">Analysing…</span>
      <div className="lanes">
        <div className="lane"><span>LLM</span><div className="lane-bar" /></div>
        <div className="lane"><span>NLP</span><div className="lane-bar" /></div>
        <div className="lane"><span>Regex</span><div className="lane-bar" /></div>
      </div>
      <p className="analysing-stage">Cross-checking · Classifying</p>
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
