import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowUp, FileText, Folder, Loader2, Mic, Plus, Sparkles, Square, Upload, X } from 'lucide-react'
import { decodeVoice } from '../lib/decodeVoice'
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
const AUDIO_EXT = /\.(mp3|wav|m4a|ogg|flac|webm|aac)$/i
const ACCEPTED_DOCS = '.txt,.pdf,.md,.markdown,.docx,.doc,.csv'
const ACCEPTED_AUDIO = '.mp3,.wav,.m4a,.ogg,.flac,.webm,.aac'

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = seconds % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

function pickAudioFormat(): string | undefined {
  if (typeof MediaRecorder.isTypeSupported !== 'function') return undefined
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']
    .find(type => MediaRecorder.isTypeSupported(type))
}

async function convertViaBackend(file: File, sourceType: 'document' | 'voice' | 'audio' = 'document'): Promise<string> {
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
  const [voiceMenuOpen, setVoiceMenuOpen] = useState(false)
  const [statusNote, setStatusNote] = useState('')
  const busyRef = useRef(false)
  const [error, setError] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const audioInputRef = useRef<HTMLInputElement>(null)
  const voiceWrapRef = useRef<HTMLDivElement>(null)
  const [voiceLanguage, setVoiceLanguage] = useState('english')
  const voiceSession = useRef<AbortController | null>(null)
  const workerRef = useRef<Worker | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)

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
    if (!voiceMenuOpen) return
    const onPointerDown = (event: MouseEvent) => {
      if (voiceWrapRef.current && !voiceWrapRef.current.contains(event.target as Node)) {
        setVoiceMenuOpen(false)
      }
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setVoiceMenuOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [voiceMenuOpen])

  useEffect(() => {
    return () => {
      voiceSession.current?.abort()
      workerRef.current?.terminate()
    }
  }, [])

  const addFiles = useCallback(async (selected: FileList) => {
    if (!selected.length) return
    setError('')
    const incoming = Array.from(selected)
    const unsupported = incoming.find((file) => !PLAIN_TEXT_EXT.test(file.name) && !DOCUMENT_EXT.test(file.name))
    if (unsupported) {
      setError(`Unsupported file "${unsupported.name}". Please attach PDF, DOCX, TXT, MD, or CSV files.`)
      return
    }

    setConverting(true)
    setStatusNote(incoming.length === 1 ? `Reading ${incoming[0].name}…` : `Reading ${incoming.length} documents…`)
    try {
      const read = await Promise.all(
        incoming.map(async (file): Promise<AttachedFile> => {
          if (PLAIN_TEXT_EXT.test(file.name)) {
            return { name: file.name, text: await file.text() }
          }
          setStatusNote(`Parsing ${file.name}…`)
          const markdown = await convertViaBackend(file, 'document')
          return { name: file.name, text: markdown }
        }),
      )
      const inserted = read.map((file) => file.text.trim()).filter(Boolean).join('\n\n')
      if (!inserted) {
        throw new Error('No readable text was found in the selected document.')
      }
      const nextText = requestText.trim()
        ? `${requestText}${/\s$/.test(requestText) ? '' : '\n\n'}${inserted}`
        : inserted
      if (nextText.length > MAX_COMBINED_CHARS) {
        throw new Error('Request and attachments must be at most 20,000 characters combined.')
      }
      setRequestText(nextText)
      window.requestAnimationFrame(() => textareaRef.current?.focus())
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setConverting(false)
      setStatusNote('')
    }
  }, [requestText])
  useImperativeHandle(ref, () => ({ focus: () => textareaRef.current?.focus(), addFiles }), [addFiles])

  function cancelVoice() {
    voiceSession.current?.abort()
    voiceSession.current = null
    workerRef.current?.terminate()
    workerRef.current = null
    setRecording(false)
    setTranscribing(false)
    setStatusNote('')
  }

  async function toggleVoiceRecording() {
    if (recording && recorderRef.current?.state === 'recording') {
      recorderRef.current.stop()
      return
    }
    if (voiceSession.current || busy || converting) return
    setError('')
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined' ||
        typeof OfflineAudioContext === 'undefined' || typeof Worker === 'undefined' || typeof WebAssembly === 'undefined') {
      setError('On-device voice input needs a supported browser and HTTPS. You can type or paste your request.')
      return
    }

    const session = new AbortController()
    voiceSession.current = session
    const fail = (message: string) => {
      if (session.signal.aborted) return
      cancelVoice()
      setError(message)
    }
    setTranscribing(true)
    setStatusNote('Waiting for microphone access...')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: { ideal: 1 }, echoCancellation: true, noiseSuppression: true },
      })
      const stopTracks = () => stream.getTracks().forEach(track => track.stop())
      if (session.signal.aborted) { stopTracks(); return }
      session.signal.addEventListener('abort', stopTracks, { once: true })

      const mimeType = pickAudioFormat()
      const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      recorderRef.current = recorder
      const chunks: Blob[] = []
      const worker = workerRef.current ??= new Worker(import.meta.env.BASE_URL + 'voice-worker.js', { type: 'module' })
      const workerFailed = () => fail('On-device transcription failed. Check your connection for the speech model download, try a shorter clip, or type your request.')
      worker.onerror = workerFailed
      worker.onmessageerror = workerFailed
      worker.onmessage = ({ data }) => {
        if (session.signal.aborted) return
        if (data.type === 'error') return workerFailed()
        if (data.type === 'loading') {
          setStatusNote('Loading the speech model on this device...')
        }
        if (data.type === 'running') {
          setStatusNote('Transcribing on this device...')
        }
        if (data.type === 'result') {
          if (data.text) {
            setRequestText(prev => prev + (prev && !/\s$/.test(prev) ? '\n\n' : '') + data.text)
            textareaRef.current?.focus()
          } else {
            setError('No speech was detected. Please try again.')
          }
          session.abort()
          voiceSession.current = null
          setTranscribing(false)
          setStatusNote('')
        }
      }
      worker.postMessage({ type: 'prepare' })
      recorder.ondataavailable = ({ data }) => { if (data.size) chunks.push(data) }
      recorder.onerror = () => fail('Recording stopped unexpectedly. Check your microphone and try again.')
      recorder.onstop = async () => {
        window.clearInterval(timer)
        stopTracks()
        setRecording(false)
        setTranscribing(true)
        setStatusNote('Preparing on-device transcription...')
        try {
          const samples = await decodeVoice(new Blob(chunks, { type: recorder.mimeType }))
          if (!session.signal.aborted) worker.postMessage({ type: 'transcribe', samples, language: voiceLanguage }, [samples.buffer])
        } catch (err) {
          fail(err instanceof Error && err.message.startsWith('No speech') ? err.message : 'The browser could not read this recording. Try again or type your request.')
        }
      }
      recorder.start()
      setRecordingSeconds(0)
      setRecording(true)
      setTranscribing(false)
      setStatusNote('')
      const started = Date.now()
      const timer = window.setInterval(() => {
        const seconds = Math.floor((Date.now() - started) / 1000)
        setRecordingSeconds(seconds)
        if (seconds >= 600 && recorder.state === 'recording') recorder.stop()
      }, 1000)
      session.signal.addEventListener('abort', () => {
        window.clearInterval(timer)
        recorder.onstop = null
        recorder.ondataavailable = null
        recorder.onerror = null
        if (recorder.state !== 'inactive') recorder.stop()
        recorderRef.current = null
        worker.onmessage = null
        worker.onerror = null
        worker.onmessageerror = null
      }, { once: true })
    } catch {
      fail('Could not start on-device recording. Check browser support and microphone permissions, or type your request.')
    }
  }

  async function handleAudioFileSelect(selected: FileList) {
    const file = selected[0]
    if (!file) return
    setError('')
    if (!AUDIO_EXT.test(file.name)) {
      setError(`Unsupported audio format "${file.name}". Please upload MP3, WAV, M4A, OGG, FLAC, WebM, or AAC.`)
      return
    }
    setTranscribing(true)
    setStatusNote(`Transcribing ${file.name}… (first run may download ~77 MB Whisper model)`)
    try {
      const transcript = await convertViaBackend(file, 'audio')
      const cleaned = transcript.trim()
      if (!cleaned) {
        setError('No speech was detected in the audio file.')
        return
      }
      setRequestText((prev) => {
        if (!prev.trim()) return cleaned
        const separator = /\s$/.test(prev) ? '' : '\n\n'
        return `${prev}${separator}${cleaned}`
      })
      window.requestAnimationFrame(() => textareaRef.current?.focus())
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setTranscribing(false)
      setStatusNote('')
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
        <input
          ref={audioInputRef}
          type="file"
          accept={ACCEPTED_AUDIO}
          hidden
          onChange={(event) => {
            if (event.target.files) void handleAudioFileSelect(event.target.files)
            event.target.value = ''
          }}
        />
        <div className="intake-actions">
          <div className="intake-actions-left">
            <button
              type="button"
              className="composer-icon-btn"
              aria-label="Add documents"
              title="Attach TXT, PDF, MD, or DOCX/DOC files"
              disabled={inputDisabled || recording}
              onClick={() => fileInputRef.current?.click()}
            >
              <Plus size={17} aria-hidden />
            </button>
            <div className="composer-voice-wrap" ref={voiceWrapRef}>
              <button
                type="button"
                className={`composer-icon-btn composer-voice-btn ${recording ? 'is-recording' : ''}`}
                aria-label={recording ? 'Stop voice recording' : 'Voice input options'}
                aria-expanded={recording ? undefined : voiceMenuOpen}
                aria-pressed={recording}
                title={recording ? 'Stop recording and transcribe' : 'Live or recorded audio input'}
                disabled={inputDisabled}
                onClick={() => {
                  if (recording) {
                    void toggleVoiceRecording()
                  } else {
                    setVoiceMenuOpen((open) => !open)
                  }
                }}
              >
                {recording ? <Square size={12} aria-hidden /> : <Mic size={16} aria-hidden />}
                {recording && <span className="composer-voice-timer">{formatDuration(recordingSeconds)}</span>}
              </button>
              {voiceMenuOpen && !recording && (
                <div className="composer-voice-popover" role="menu" aria-label="Voice input options">
                  <button
                    type="button"
                    className="composer-voice-option"
                    role="menuitem"
                    onClick={() => {
                      setVoiceMenuOpen(false)
                      void toggleVoiceRecording()
                    }}
                  >
                    <Mic size={16} aria-hidden />
                    <span>
                      <strong>Live audio</strong>
                      <small>Speak in browser. May take ~77 MB on first use.</small>
                    </span>
                  </button>
                  <button
                    type="button"
                    className="composer-voice-option"
                    role="menuitem"
                    onClick={() => {
                      setVoiceMenuOpen(false)
                      audioInputRef.current?.click()
                    }}
                  >
                    <Upload size={16} aria-hidden />
                    <span>
                      <strong>Recorded audio</strong>
                      <small>Upload MP3, WAV, M4A, OGG, FLAC, WebM, or AAC.</small>
                    </span>
                  </button>
                </div>
              )}
            </div>
            <select aria-label="Spoken language" title="Spoken language" value={voiceLanguage}
              disabled={inputDisabled || recording} onChange={e => setVoiceLanguage(e.target.value)}>
              <option value="">Auto-detect language</option>
              {['English', 'Hindi'].map(language =>
                <option key={language} value={language.toLowerCase()}>{language}</option>)}
            </select>
            {transcribing && <button type="button" className="composer-voice-cancel" onClick={cancelVoice}>Cancel voice input</button>}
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
        {statusNote && (
          <div role="status" className="composer-status-note">
            <Loader2 size={14} className="composer-spin" aria-hidden />
            <span>{statusNote}</span>
          </div>
        )}
        {error && <div role="alert" className="message-banner error-banner inline">{error}</div>}
      </form>
    </section>
    <p className="composer-hint">
      <Sparkles size={14} aria-hidden />
      <span>Use <strong>+</strong> to attach <strong>PDF, DOCX, TXT, MD, or CSV</strong> files, or use <strong>Voice</strong> for live or recorded audio input.</span>
    </p>
  </div>
})
