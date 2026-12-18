import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowUp, FileText, Folder, Mic, Plus, Sparkles, Square, X } from 'lucide-react'
import { useApi } from '../lib/auth'
import { useAnalysisLoading } from './analysisLoadingContext'
import type { ClientInput, Project } from '../types/api'

type ComposerScope = { kind: 'home' } | { kind: 'project'; projectId: string }
type AttachedFile = { name: string; text: string }
export interface ChatComposerProps {
  scope: ComposerScope
  chatId?: string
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
export interface ChatComposerHandle { focus: () => void; addFiles: (files: FileList) => Promise<void> }

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const MAX_COMBINED_CHARS = 20000
const PLAIN_TEXT_EXT = /\.(txt|md|markdown|csv)$/i
const DOCUMENT_EXT = /\.(pdf|docx|doc)$/i
const ACCEPTED_DOCS = '.pdf,.docx,.doc,.txt,.md,.markdown,.csv'

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

function pickAudioFormat(): { mimeType?: string; extension: string } {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return { extension: 'webm' }
  }
  const candidates: Array<{ mimeType: string; extension: string }> = [
    { mimeType: 'audio/webm;codecs=opus', extension: 'webm' },
    { mimeType: 'audio/webm', extension: 'webm' },
    { mimeType: 'audio/ogg;codecs=opus', extension: 'ogg' },
    { mimeType: 'audio/mp4', extension: 'm4a' },
  ]
  const match = candidates.find((candidate) => MediaRecorder.isTypeSupported(candidate.mimeType))
  return match ?? { extension: 'webm' }
}

async function convertViaBackend(file: File, sourceType: 'document' | 'voice'): Promise<string> {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('source_type', sourceType)

  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}/api/v1/inputs/convert`, {
      method: 'POST',
      credentials: 'include',
      body: formData,
    })
  } catch {
    throw new Error('Cannot reach the BriefReady API to process this input. Check that the backend is running.')
  }

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as {
      error?: { message?: string }
      detail?: { message?: string } | string
    } | null
    const detailMessage = typeof body?.detail === 'string' ? body.detail : body?.detail?.message
    throw new Error(body?.error?.message || detailMessage || `Could not process ${file.name} (${response.status})`)
  }

  const result = (await response.json()) as { markdown?: string }
  return result.markdown ?? ''
}

export const ChatComposer = forwardRef<ChatComposerHandle, ChatComposerProps>(function ChatComposer(
  { scope, chatId, onAfterSubmit, defaultProjectType, selectedProject, onChooseProject, onRemoveProject, compact = false }, ref,
) {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const [requestText, setRequestText] = useState('')
  const [files, setFiles] = useState<AttachedFile[]>([])
  const [requestToken, setRequestToken] = useState(() => crypto.randomUUID())
  const [busy, setBusy] = useState(false)
  const [converting, setConverting] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [recording, setRecording] = useState(false)
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [statusNote, setStatusNote] = useState('')
  const busyRef = useRef(false)
  const [error, setError] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const mediaStreamRef = useRef<MediaStream | null>(null)
  const audioChunksRef = useRef<Blob[]>([])
  const recordingTimerRef = useRef<number | null>(null)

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

  useEffect(() => {
    return () => {
      if (recordingTimerRef.current !== null) window.clearInterval(recordingTimerRef.current)
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.onstop = null
        mediaRecorderRef.current.stop()
      }
      mediaStreamRef.current?.getTracks().forEach((track) => track.stop())
    }
  }, [])

  const addFiles = useCallback(async (selected: FileList) => {
    if (!selected.length) return
    setError('')
    const incoming = Array.from(selected)
    const unsupported = incoming.find((file) => !PLAIN_TEXT_EXT.test(file.name) && !DOCUMENT_EXT.test(file.name))
    if (unsupported) {
      setError(`Unsupported file "${unsupported.name}". Please attach PDF, DOCX, DOC, TXT, MD, or CSV files.`)
      return
    }

    const needsBackend = incoming.some((file) => DOCUMENT_EXT.test(file.name))
    if (needsBackend) {
      setConverting(true)
      setStatusNote(incoming.length === 1 ? `Extracting text from ${incoming[0].name}…` : `Extracting text from ${incoming.length} documents…`)
    }
    try {
      const read = await Promise.all(
        incoming.map(async (file): Promise<AttachedFile> => {
          if (PLAIN_TEXT_EXT.test(file.name)) {
            return { name: file.name, text: await file.text() }
          }
          const markdown = await convertViaBackend(file, 'document')
          return { name: file.name, text: markdown }
        }),
      )
      const next = [...files, ...read]
      if (next.reduce((length, file) => length + file.text.length + file.name.length + 10, requestText.length) > MAX_COMBINED_CHARS) {
        throw new Error('Request and attachments must be at most 20,000 characters combined.')
      }
      setFiles(next)
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setConverting(false)
      setStatusNote('')
    }
  }, [files, requestText])
  useImperativeHandle(ref, () => ({ focus: () => textareaRef.current?.focus(), addFiles }), [addFiles])

  function stopStreamTracks() {
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop())
    mediaStreamRef.current = null
  }

  async function toggleVoiceRecording() {
    if (busy || converting || transcribing) return
    setError('')

    if (recording) {
      if (recordingTimerRef.current !== null) {
        window.clearInterval(recordingTimerRef.current)
        recordingTimerRef.current = null
      }
      setRecording(false)
      mediaRecorderRef.current?.stop()
      stopStreamTracks()
      return
    }

    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Voice recording is not supported in this browser.')
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      mediaStreamRef.current = stream
      const { mimeType, extension } = pickAudioFormat()
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      mediaRecorderRef.current = recorder
      audioChunksRef.current = []

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) audioChunksRef.current.push(event.data)
      }

      recorder.onerror = () => {
        stopStreamTracks()
        if (recordingTimerRef.current !== null) {
          window.clearInterval(recordingTimerRef.current)
          recordingTimerRef.current = null
        }
        setRecording(false)
        setError('Could not record audio. Please check microphone permissions and try again.')
      }

      recorder.onstop = () => {
        const blobType = recorder.mimeType || mimeType || `audio/${extension}`
        const blob = new Blob(audioChunksRef.current, { type: blobType })
        audioChunksRef.current = []
        if (blob.size === 0) {
          setError('No audio was captured. Please try speaking again.')
          return
        }
        const audioFile = new File([blob], `voice-input.${extension}`, { type: blobType })
        setTranscribing(true)
        setStatusNote('Transcribing voice input…')
        void convertViaBackend(audioFile, 'voice')
          .then((transcript) => {
            const cleaned = transcript.trim()
            if (!cleaned) {
              setError('No speech was detected in the recording.')
              return
            }
            setRequestText((prev) => {
              if (!prev.trim()) return cleaned
              const separator = /\s$/.test(prev) ? '' : '\n\n'
              return `${prev}${separator}${cleaned}`
            })
            window.requestAnimationFrame(() => textareaRef.current?.focus())
          })
          .catch((reason) => {
            setError((reason as Error).message)
          })
          .finally(() => {
            setTranscribing(false)
            setStatusNote('')
          })
      }

      recorder.start()
      setRecordingSeconds(0)
      setRecording(true)
      recordingTimerRef.current = window.setInterval(() => {
        setRecordingSeconds((prev) => prev + 1)
      }, 1000)
    } catch {
      stopStreamTracks()
      setError('Microphone access was denied or is unavailable.')
    }
  }

  function removeFile(indexToRemove: number) {
    setFiles((prev) => prev.filter((_, index) => index !== indexToRemove))
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = [requestText.trim(), ...files.map((file) => `File: ${file.name}\n${file.text}`)].filter(Boolean).join('\n\n')
    if (!text || busyRef.current || converting || transcribing || recording) return
    busyRef.current = true; setBusy(true); setError('')
    try {
      if (selectedProject) {
        const available = await api.listProjects()
        if (!available.some((project) => project.id === selectedProject.id)) throw new Error('This project is no longer available. Choose another project or remove the selection.')
      }
      analysisLoading.start()
      const result = await api.quickAnalysis({
        project_id: scope.kind === 'project' && scope.projectId !== 'standalone' ? scope.projectId : null,
        chat_id: chatId ?? null,
        input: { text, source_id: 'client_request', project_type: defaultProjectType ?? 'unknown' },
        request_token: requestToken,
      }, analysisLoading.stage)
      onAfterSubmit?.()
      const path = result.project_id ? `/app/p/${result.project_id}/c/${result.chat_id}/r/${result.run.id}` : `/app/c/${result.chat_id}/r/${result.run.id}`
      analysisLoading.complete(path)
      navigate(path)
    } catch (reason) {
      setError((reason as Error).message)
      setRequestToken(crypto.randomUUID())
      setBusy(false); busyRef.current = false
      analysisLoading.fail()
    }
  }

  const inputDisabled = busy || converting || transcribing

  return <div className="composer-wrap">
    <section className={`composer-shell card ${compact ? 'project-composer' : ''}`} aria-label="Chat composer">
      <form onSubmit={(event) => void submit(event)} className="intake-form">
        <textarea ref={textareaRef} value={requestText} onChange={(event) => setRequestText(event.target.value)} placeholder="Paste a client request, attach a document, or use voice..." aria-label="Client request text" rows={3} />
        {files.length > 0 && (
          <ul className="composer-attachments" aria-label="Attached documents">
            {files.map((file, index) => (
              <li key={`${file.name}-${index}`}>
                <FileText size={12} aria-hidden />
                <span title={file.name}>{file.name}</span>
                <button type="button" aria-label={`Remove ${file.name}`} onClick={() => removeFile(index)} disabled={inputDisabled}>
                  <X size={12} aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
        <input
          ref={fileInputRef}
          type="file"
          accept={ACCEPTED_DOCS}
          multiple
          hidden
          onChange={(event) => {
            if (event.target.files) void addFiles(event.target.files)
            event.target.value = ''
          }}
        />
        <div className="intake-actions">
          <div className="intake-actions-left">
            <button
              type="button"
              className="composer-icon-btn"
              aria-label="Add documents"
              title="Add documents (PDF, DOCX, DOC, TXT, MD, CSV)"
              disabled={inputDisabled || recording}
              onClick={() => fileInputRef.current?.click()}
            >
              <Plus size={17} aria-hidden />
            </button>
            <button
              type="button"
              className={`composer-icon-btn composer-voice-btn ${recording ? 'is-recording' : ''}`}
              aria-label={recording ? 'Stop voice recording' : 'Record voice input'}
              aria-pressed={recording}
              title={recording ? 'Stop recording and transcribe' : 'Speak your requirements'}
              disabled={inputDisabled}
              onClick={() => void toggleVoiceRecording()}
            >
              {recording ? <Square size={12} aria-hidden /> : <Mic size={16} aria-hidden />}
              {recording && <span className="composer-voice-timer">{formatDuration(recordingSeconds)}</span>}
            </button>
            {selectedProject && onChooseProject && onRemoveProject && (
              <span className="composer-project-chip">
                <button type="button" className="composer-project-name" title={`Change project: ${selectedProject.name}`} onClick={onChooseProject}>
                  <Folder size={14} /><span>{selectedProject.name}</span>
                </button>
                <button type="button" className="composer-project-remove" aria-label="Remove selected project" onClick={onRemoveProject}>
                  <X size={13} />
                </button>
              </span>
            )}
          </div>
          <button
            type="submit"
            className="composer-submit"
            aria-label={busy ? 'Analysing request' : 'Submit request'}
            title={busy ? 'Analysing request' : 'Submit request (Ctrl+Enter)'}
            disabled={inputDisabled || recording || (!requestText.trim() && files.length === 0)}
          >
            <ArrowUp size={18} aria-hidden />
          </button>
        </div>
        {statusNote && <div role="status" className="composer-status-note">{statusNote}</div>}
        {error && <div role="alert" className="message-banner error-banner inline">{error}</div>}
      </form>
    </section>
    <p className="composer-hint">
      <Sparkles size={13} aria-hidden />
      <span><strong>Multimodal input:</strong> Click <strong>+</strong> to attach PDF or Word documents, or tap the <strong>mic</strong> to speak instead of typing.</span>
    </p>
  </div>
})
