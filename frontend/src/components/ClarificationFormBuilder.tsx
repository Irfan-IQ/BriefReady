import { useEffect, useMemo, useState } from 'react'
import {
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Copy,
  ExternalLink,
  Eye,
  Plus,
  Save,
  Send,
  SlidersHorizontal,
  Trash2,
} from 'lucide-react'
import { Modal } from './Modal'
import { ClarificationQuestionRenderer } from './ClarificationQuestionRenderer'
import { clarificationFormApi } from '../lib/clarificationFormApi'
import { validateAllAnswers } from '../lib/clarificationValidation'
import type { ClarificationQuestion } from '../types/api'
import type {
  ClarificationAnswerValue,
  ClarificationFormSource,
  ClarificationQuestionType,
  FormResponse,
  OptionDefinition,
  PublishResponse,
  QuestionCreate,
  QuestionResponse,
  ValidationConfig,
} from '../types/clarificationForm'

interface Props {
  open: boolean
  onClose: () => void
  source: ClarificationFormSource
  sourceLabel?: string
  runId?: string
  initialQuestions?: ClarificationQuestion[]
  existingFormId?: string | null
  onPublished?: (form: PublishResponse) => void
  onOpenManagement?: () => void
}

interface DraftQuestion {
  localId: string
  serverId?: string
  question_text: string
  question_type: ClarificationQuestionType
  description: string
  required: boolean
  options: OptionDefinition[]
  validation_config: ValidationConfig
  source_metadata?: Record<string, unknown> | null
}

const QUESTION_TYPE_LABELS: { value: ClarificationQuestionType; label: string }[] = [
  { value: 'short_text', label: 'Short text' },
  { value: 'long_text', label: 'Long text' },
  { value: 'single_choice', label: 'Single choice' },
  { value: 'multiple_choice', label: 'Multiple choice' },
  { value: 'number', label: 'Number' },
  { value: 'date', label: 'Date' },
  { value: 'boolean', label: 'Yes / No' },
]

function makeOptionId(): string {
  return `opt_${Math.random().toString(36).slice(2, 9)}`
}

function sanitizeValidationForType(
  qtype: ClarificationQuestionType,
  cfg: ValidationConfig,
  options: OptionDefinition[],
): { validation_config: ValidationConfig; options: OptionDefinition[] } {
  const isChoice = qtype === 'single_choice' || qtype === 'multiple_choice'
  const nextOptions = isChoice
    ? (options.length > 0
        ? options
        : [
            { id: makeOptionId(), label: 'Option 1' },
            { id: makeOptionId(), label: 'Option 2' },
          ])
    : []

  const nextCfg: ValidationConfig = {}
  if (isChoice) {
    if (cfg.allow_other) nextCfg.allow_other = true
    if (cfg.allow_unsure) nextCfg.allow_unsure = true
    if (qtype === 'multiple_choice') {
      if (cfg.min_selections != null) nextCfg.min_selections = cfg.min_selections
      if (cfg.max_selections != null) nextCfg.max_selections = cfg.max_selections
    }
  } else if (qtype === 'short_text' || qtype === 'long_text') {
    if (cfg.min_length != null) nextCfg.min_length = cfg.min_length
    if (cfg.max_length != null) nextCfg.max_length = cfg.max_length
  } else if (qtype === 'number') {
    if (cfg.minimum != null) nextCfg.minimum = cfg.minimum
    if (cfg.maximum != null) nextCfg.maximum = cfg.maximum
    if (cfg.unit) nextCfg.unit = cfg.unit
  } else if (qtype === 'date') {
    if (cfg.min_date) nextCfg.min_date = cfg.min_date
    if (cfg.max_date) nextCfg.max_date = cfg.max_date
  }
  return { validation_config: nextCfg, options: nextOptions }
}

function toLocalDateTimeInput(iso: string | null): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function fromLocalDateTimeInput(val: string): string | null {
  if (!val) return null
  const d = new Date(val)
  if (Number.isNaN(d.getTime())) return null
  return d.toISOString()
}

function mapServerQuestion(q: QuestionResponse): DraftQuestion {
  return {
    localId: q.id,
    serverId: q.id,
    question_text: q.question_text,
    question_type: q.question_type,
    description: q.description ?? '',
    required: q.required,
    options: q.options ?? [],
    validation_config: q.validation_config ?? {},
    source_metadata: q.source_metadata ?? null,
  }
}

export function ClarificationFormBuilder({
  open,
  onClose,
  source,
  sourceLabel,
  runId,
  initialQuestions = [],
  existingFormId = null,
  onPublished,
  onOpenManagement,
}: Props) {
  const [tab, setTab] = useState<'configure' | 'preview'>('configure')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [publishing, setPublishing] = useState(false)
  const [confirmPublish, setConfirmPublish] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [dirty, setDirty] = useState(false)
  const [fallbackNotice, setFallbackNotice] = useState('')

  const [formId, setFormId] = useState<string | null>(existingFormId)
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [briefSummary, setBriefSummary] = useState('')
  const [expiresAtLocal, setExpiresAtLocal] = useState('')
  const [maxSubmissions, setMaxSubmissions] = useState(1)
  const [questions, setQuestions] = useState<DraftQuestion[]>([])

  // Preview state (interactive, never submits)
  const [previewAnswers, setPreviewAnswers] = useState<Record<string, ClarificationAnswerValue>>({})
  const [previewErrors, setPreviewErrors] = useState<Record<string, string>>({})

  // Publish success state (ephemeral only)
  const [publishedResult, setPublishedResult] = useState<PublishResponse | null>(null)
  const [copiedLink, setCopiedLink] = useState(false)

  useEffect(() => {
    if (!open) return
    let cancelled = false

    async function init() {
      setTab('configure')
      setError('')
      setNotice('')
      setFallbackNotice('')
      setConfirmPublish(false)
      setPublishedResult(null)
      setCopiedLink(false)
      setPreviewAnswers({})
      setPreviewErrors({})
      setDirty(false)
      setLoading(true)
      try {
        if (existingFormId) {
          const form = await clarificationFormApi.getForm(existingFormId)
          if (cancelled) return
          setFormId(form.id)
          setTitle(form.title)
          setDescription(form.description)
          setBriefSummary(form.brief_summary)
          setExpiresAtLocal(toLocalDateTimeInput(form.expires_at))
          setMaxSubmissions(form.max_submissions)
          setQuestions(
            [...form.questions]
              .sort((a, b) => a.display_order - b.display_order)
              .map(mapServerQuestion),
          )
        } else {
          setFormId(null)
          const defaultTitle = sourceLabel
            ? `${sourceLabel} — Client Clarification`
            : 'Client Clarification Form'
          setTitle(defaultTitle)
          setDescription('')
          setExpiresAtLocal('')
          setMaxSubmissions(1)

          // Try intelligent backend suggestions first
          const effectiveSourceType = source.kind === 'chat' ? 'analysis_run' : (runId ? 'analysis_run' : 'project_ledger')
          try {
            const suggestionsRes = await clarificationFormApi.getFormSuggestionsForSource(source, {
              source_type: effectiveSourceType,
              analysis_run_id: runId ?? null,
              question_ids: initialQuestions.length > 0 ? initialQuestions.map((q) => q.id) : null,
              max_questions: 20,
            })
            if (cancelled) return
            if (suggestionsRes.proposed_brief_summary) {
              setBriefSummary(suggestionsRes.proposed_brief_summary)
            } else {
              setBriefSummary('')
            }
            if (suggestionsRes.suggestions.length > 0) {
              setQuestions(
                suggestionsRes.suggestions.map((s) => ({
                  localId: `sug_${s.source_question_id}_${Math.random().toString(36).slice(2, 6)}`,
                  question_text: s.question_text,
                  question_type: s.question_type,
                  description: s.description ?? '',
                  required: s.required,
                  options: s.options ?? [],
                  validation_config: s.validation_config ?? {},
                })),
              )
              setLoading(false)
              return
            }
          } catch {
            // Fall through to editable short_text fallback
          }

          if (cancelled) return
          setBriefSummary('')
          if (initialQuestions.length > 0) {
            setFallbackNotice(
              'Smart question suggestions were unavailable; loaded questions as editable short-text items.',
            )
            setQuestions(
              initialQuestions.map((q) => ({
                localId: `init_${q.id}`,
                question_text: q.question,
                question_type: 'short_text',
                description: q.reason || '',
                required: q.blocking,
                options: [],
                validation_config: {},
              })),
            )
          } else {
            setQuestions([])
          }
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Unable to load clarification form.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    void init()
    return () => {
      cancelled = true
    }
  }, [open, existingFormId, source, sourceLabel, runId, initialQuestions])

  const previewQuestions: QuestionResponse[] = useMemo(
    () =>
      questions.map((q, idx) => ({
        id: q.localId,
        question_text: q.question_text || 'Untitled question',
        question_type: q.question_type,
        description: q.description || null,
        required: q.required,
        display_order: idx + 1,
        options: q.options,
        validation_config: q.validation_config,
        created_at: '',
        updated_at: '',
      })),
    [questions],
  )

  function handleCloseAttempt() {
    if (dirty && !publishedResult) {
      const ok = window.confirm('You have unsaved changes. Discard them and close?')
      if (!ok) return
    }
    onClose()
  }

  function updateQuestion(localId: string, patch: Partial<DraftQuestion>) {
    setDirty(true)
    setQuestions((prev) =>
      prev.map((q) => (q.localId === localId ? { ...q, ...patch } : q)),
    )
  }

  function handleTypeChange(localId: string, nextType: ClarificationQuestionType) {
    setDirty(true)
    setQuestions((prev) =>
      prev.map((q) => {
        if (q.localId !== localId) return q
        const sanitized = sanitizeValidationForType(nextType, q.validation_config, q.options)
        return {
          ...q,
          question_type: nextType,
          options: sanitized.options,
          validation_config: sanitized.validation_config,
        }
      }),
    )
  }

  function moveQuestion(index: number, direction: -1 | 1) {
    const target = index + direction
    if (target < 0 || target >= questions.length) return
    setDirty(true)
    setQuestions((prev) => {
      const next = [...prev]
      const [item] = next.splice(index, 1)
      next.splice(target, 0, item)
      return next
    })
  }

  function removeQuestion(localId: string) {
    setDirty(true)
    setQuestions((prev) => prev.filter((q) => q.localId !== localId))
  }

  function addBlankQuestion() {
    setDirty(true)
    setQuestions((prev) => [
      ...prev,
      {
        localId: `new_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
        question_text: '',
        question_type: 'short_text',
        description: '',
        required: false,
        options: [],
        validation_config: {},
      },
    ])
  }

  function validateBuilder(): string | null {
    if (!title.trim()) return 'Please enter a form title.'
    if (questions.length === 0) return 'Add at least one question before saving or publishing.'
    for (let i = 0; i < questions.length; i++) {
      const q = questions[i]
      if (!q.question_text.trim()) return `Question ${i + 1} cannot be blank.`
      if (q.question_type === 'single_choice' || q.question_type === 'multiple_choice') {
        if (q.options.length === 0) {
          return `Question ${i + 1} needs at least one option.`
        }
        const labels = q.options.map((o) => o.label.trim().toLowerCase())
        if (labels.some((l) => !l)) return `Question ${i + 1} has a blank option label.`
        if (new Set(labels).size !== labels.length) {
          return `Question ${i + 1} has duplicate option labels.`
        }
      }
    }
    if (maxSubmissions < 1 || maxSubmissions > 100) {
      return 'Maximum submissions must be between 1 and 100.'
    }
    return null
  }

  async function saveDraft(): Promise<FormResponse | null> {
    const validationErr = validateBuilder()
    if (validationErr) {
      setError(validationErr)
      return null
    }
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const expiresAtIso = fromLocalDateTimeInput(expiresAtLocal)
      const questionPayloads: QuestionCreate[] = questions.map((q, idx) => ({
        question_text: q.question_text.trim(),
        question_type: q.question_type,
        description: q.description.trim() || null,
        required: q.required,
        display_order: idx + 1,
        options: q.options.map((o) => ({ id: o.id, label: o.label.trim() })),
        validation_config: q.validation_config,
      }))

      let savedForm: FormResponse
      if (!formId) {
        savedForm = await clarificationFormApi.createForm({
          project_id: source.kind === 'project' ? source.projectId : null,
          chat_id: source.kind === 'chat' ? source.chatId : null,
          title: title.trim(),
          description: description.trim(),
          brief_summary: briefSummary.trim(),
          expires_at: expiresAtIso,
          max_submissions: maxSubmissions,
          questions: questionPayloads,
        })
      } else {
        await clarificationFormApi.updateForm(formId, {
          title: title.trim(),
          description: description.trim(),
          brief_summary: briefSummary.trim(),
          expires_at: expiresAtIso,
          max_submissions: maxSubmissions,
        })
        const current = await clarificationFormApi.getForm(formId)
        const existingIds = new Set(current.questions.map((q) => q.id))
        const keptServerIds = new Set(questions.map((q) => q.serverId).filter(Boolean) as string[])

        for (const oldId of existingIds) {
          if (!keptServerIds.has(oldId)) {
            await clarificationFormApi.deleteQuestion(formId, oldId)
          }
        }

        const orderedIds: string[] = []
        for (const q of questions) {
          const payload: QuestionCreate = {
            question_text: q.question_text.trim(),
            question_type: q.question_type,
            description: q.description.trim() || null,
            required: q.required,
            display_order: orderedIds.length + 1,
            options: q.options.map((o) => ({ id: o.id, label: o.label.trim() })),
            validation_config: q.validation_config,
          }
          if (q.serverId && existingIds.has(q.serverId)) {
            await clarificationFormApi.updateQuestion(formId, q.serverId, {
              question_text: payload.question_text,
              question_type: payload.question_type,
              description: payload.description,
              required: payload.required,
              options: payload.options,
              validation_config: payload.validation_config,
            })
            orderedIds.push(q.serverId)
          } else {
            const created = await clarificationFormApi.addQuestion(formId, payload)
            orderedIds.push(created.id)
          }
        }
        savedForm = await clarificationFormApi.reorderQuestions(formId, orderedIds)
      }

      setFormId(savedForm.id)
      setQuestions(
        [...savedForm.questions]
          .sort((a, b) => a.display_order - b.display_order)
          .map(mapServerQuestion),
      )
      setDirty(false)
      setNotice('Draft saved.')
      return savedForm
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save draft.')
      return null
    } finally {
      setSaving(false)
    }
  }

  async function handlePublish() {
    const saved = await saveDraft()
    if (!saved) return
    setPublishing(true)
    setError('')
    try {
      const published = await clarificationFormApi.publishForm(saved.id)
      setPublishedResult(published)
      setConfirmPublish(false)
      setDirty(false)
      onPublished?.(published)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to publish form.')
    } finally {
      setPublishing(false)
    }
  }

  function getShareUrl(pub: PublishResponse): string {
    if (pub.share_url && /^https?:\/\//i.test(pub.share_url)) {
      return pub.share_url
    }
    return `${window.location.origin}/clarification/${pub.public_token}`
  }

  async function copyShareUrl(url: string) {
    try {
      await navigator.clipboard.writeText(url)
      setCopiedLink(true)
      setTimeout(() => setCopiedLink(false), 2500)
    } catch {
      setError('Clipboard unavailable. Select and copy the link manually.')
    }
  }

  return (
    <Modal
      open={open}
      onClose={handleCloseAttempt}
      size="wide"
      title={publishedResult ? 'Form Published' : 'Create Client Clarification Form'}
      subtitle={
        publishedResult
          ? undefined
          : 'Review and customize the questions before sharing them with your client.'
      }
    >
      {loading ? (
        <div className="cf-builder-loading">Loading clarification form…</div>
      ) : publishedResult ? (
        <div className="cf-publish-success">
          <div className="cf-publish-icon" aria-hidden>
            <CheckCircle2 size={36} />
          </div>
          <h3>Your clarification form is ready</h3>
          <p className="cf-publish-sub">
            Share this link with your client to collect their responses.
          </p>

          <div className="cf-share-box">
            <input
              type="text"
              readOnly
              aria-label="Shareable clarification form link"
              className="cf-input cf-share-input"
              value={getShareUrl(publishedResult)}
              onFocus={(e) => e.currentTarget.select()}
            />
            <button
              type="button"
              className="primary-button"
              onClick={() => void copyShareUrl(getShareUrl(publishedResult))}
            >
              <Copy size={15} aria-hidden />
              {copiedLink ? 'Copied' : 'Copy link'}
            </button>
          </div>

          <p className="cf-publish-notice">
            Anyone with this link can respond. No BriefReady account is required.
          </p>

          <div className="cf-publish-meta">
            <span>
              <strong>Submission limit:</strong> {publishedResult.max_submissions}{' '}
              {publishedResult.max_submissions === 1 ? 'response' : 'responses'}
            </span>
            {publishedResult.expires_at && (
              <span>
                <strong>Expires:</strong>{' '}
                {new Date(publishedResult.expires_at).toLocaleString()}
              </span>
            )}
          </div>

          <div className="cf-publish-actions">
            <a
              href={getShareUrl(publishedResult)}
              target="_blank"
              rel="noopener noreferrer"
              className="secondary-button"
            >
              <ExternalLink size={15} aria-hidden /> Open form
            </a>
            {onOpenManagement && (
              <button
                type="button"
                className="secondary-button"
                onClick={() => {
                  onClose()
                  onOpenManagement()
                }}
              >
                Manage form
              </button>
            )}
            <button type="button" className="primary-button" onClick={onClose}>
              Done
            </button>
          </div>
        </div>
      ) : (
        <div className="cf-builder">
          <div className="cf-builder-tabs" role="tablist" aria-label="Form builder views">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'configure'}
              className={`cf-tab-btn${tab === 'configure' ? ' active' : ''}`}
              onClick={() => setTab('configure')}
            >
              <SlidersHorizontal size={15} aria-hidden /> Configure
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'preview'}
              className={`cf-tab-btn${tab === 'preview' ? ' active' : ''}`}
              onClick={() => setTab('preview')}
            >
              <Eye size={15} aria-hidden /> Preview
            </button>
          </div>

          {fallbackNotice && <p className="br-inline-notice">{fallbackNotice}</p>}
          {error && <p className="br-inline-error" role="alert">{error}</p>}
          {notice && <p className="br-inline-notice" role="status">{notice}</p>}

          {tab === 'configure' ? (
            <div className="cf-builder-configure">
              <section className="cf-settings-card">
                <h4>Form settings</h4>
                <div className="cf-field">
                  <label htmlFor="cf-form-title">Form title</label>
                  <input
                    id="cf-form-title"
                    type="text"
                    className="cf-input"
                    value={title}
                    maxLength={200}
                    onChange={(e) => {
                      setTitle(e.target.value)
                      setDirty(true)
                    }}
                  />
                </div>
                <div className="cf-field">
                  <label htmlFor="cf-form-desc">Client-facing description (optional)</label>
                  <textarea
                    id="cf-form-desc"
                    className="cf-textarea"
                    rows={2}
                    value={description}
                    maxLength={10000}
                    placeholder="Add context or instructions for your client..."
                    onChange={(e) => {
                      setDescription(e.target.value)
                      setDirty(true)
                    }}
                  />
                </div>
                <div className="cf-field">
                  <label htmlFor="cf-form-summary">Brief summary (optional, visible to client)</label>
                  <textarea
                    id="cf-form-summary"
                    className="cf-textarea"
                    rows={2}
                    value={briefSummary}
                    maxLength={20000}
                    placeholder="Optional short summary of the project..."
                    onChange={(e) => {
                      setBriefSummary(e.target.value)
                      setDirty(true)
                    }}
                  />
                </div>
                <div className="cf-settings-row">
                  <div className="cf-field">
                    <label htmlFor="cf-form-expires">Expiration date & time (optional)</label>
                    <input
                      id="cf-form-expires"
                      type="datetime-local"
                      className="cf-input"
                      value={expiresAtLocal}
                      onChange={(e) => {
                        setExpiresAtLocal(e.target.value)
                        setDirty(true)
                      }}
                    />
                  </div>
                  <div className="cf-field">
                    <label htmlFor="cf-form-max-sub">Maximum submissions</label>
                    <input
                      id="cf-form-max-sub"
                      type="number"
                      min={1}
                      max={100}
                      className="cf-input"
                      value={maxSubmissions}
                      onChange={(e) => {
                        setMaxSubmissions(Math.max(1, Math.min(100, Number(e.target.value) || 1)))
                        setDirty(true)
                      }}
                    />
                    <small className="cf-help-text">
                      Allow one response for a single client, or increase the limit to collect responses from multiple stakeholders.
                    </small>
                  </div>
                </div>
              </section>

              <section className="cf-questions-editor">
                <div className="cf-questions-editor-head">
                  <h4>Questions ({questions.length})</h4>
                  <button type="button" className="secondary-button" onClick={addBlankQuestion}>
                    <Plus size={14} aria-hidden /> Add question
                  </button>
                </div>

                {questions.length === 0 ? (
                  <p className="br-empty">No questions yet. Add a question to get started.</p>
                ) : (
                  <div className="cf-editor-list">
                    {questions.map((q, idx) => (
                      <div key={q.localId} className="cf-editor-card">
                        <div className="cf-editor-card-head">
                          <span className="cf-question-num">Q{idx + 1}</span>
                          <div className="cf-editor-card-controls">
                            <button
                              type="button"
                              className="cf-icon-btn"
                              aria-label={`Move question ${idx + 1} up`}
                              disabled={idx === 0}
                              onClick={() => moveQuestion(idx, -1)}
                            >
                              <ArrowUp size={14} />
                            </button>
                            <button
                              type="button"
                              className="cf-icon-btn"
                              aria-label={`Move question ${idx + 1} down`}
                              disabled={idx === questions.length - 1}
                              onClick={() => moveQuestion(idx, 1)}
                            >
                              <ArrowDown size={14} />
                            </button>
                            <button
                              type="button"
                              className="cf-icon-btn danger"
                              aria-label={`Remove question ${idx + 1}`}
                              onClick={() => removeQuestion(q.localId)}
                            >
                              <Trash2 size={14} />
                            </button>
                          </div>
                        </div>

                        <div className="cf-field">
                          <label htmlFor={`cf-qt-${q.localId}`}>Question text</label>
                          <input
                            id={`cf-qt-${q.localId}`}
                            type="text"
                            className="cf-input"
                            value={q.question_text}
                            maxLength={2000}
                            placeholder="Enter your question..."
                            onChange={(e) => updateQuestion(q.localId, { question_text: e.target.value })}
                          />
                        </div>

                        <div className="cf-settings-row">
                          <div className="cf-field">
                            <label htmlFor={`cf-qtype-${q.localId}`}>Question type</label>
                            <select
                              id={`cf-qtype-${q.localId}`}
                              className="cf-input"
                              value={q.question_type}
                              onChange={(e) =>
                                handleTypeChange(q.localId, e.target.value as ClarificationQuestionType)
                              }
                            >
                              {QUESTION_TYPE_LABELS.map((opt) => (
                                <option key={opt.value} value={opt.value}>
                                  {opt.label}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div className="cf-field cf-checkbox-field">
                            <label className="cf-inline-check">
                              <input
                                type="checkbox"
                                checked={q.required}
                                onChange={(e) => updateQuestion(q.localId, { required: e.target.checked })}
                              />
                              <span>Required</span>
                            </label>
                          </div>
                        </div>

                        <div className="cf-field">
                          <label htmlFor={`cf-qdesc-${q.localId}`}>Helper description (optional)</label>
                          <input
                            id={`cf-qdesc-${q.localId}`}
                            type="text"
                            className="cf-input"
                            value={q.description}
                            maxLength={4000}
                            placeholder="Optional context for the client..."
                            onChange={(e) => updateQuestion(q.localId, { description: e.target.value })}
                          />
                        </div>

                        {(q.question_type === 'single_choice' || q.question_type === 'multiple_choice') && (
                          <div className="cf-options-editor">
                            <span className="cf-sublabel">Options</span>
                            {q.options.map((opt, oIdx) => (
                              <div key={opt.id} className="cf-option-row">
                                <input
                                  type="text"
                                  className="cf-input"
                                  aria-label={`Option ${oIdx + 1}`}
                                  value={opt.label}
                                  maxLength={300}
                                  onChange={(e) => {
                                    const nextOpts = q.options.map((o) =>
                                      o.id === opt.id ? { ...o, label: e.target.value } : o,
                                    )
                                    updateQuestion(q.localId, { options: nextOpts })
                                  }}
                                />
                                <button
                                  type="button"
                                  className="cf-icon-btn danger"
                                  aria-label={`Remove option ${oIdx + 1}`}
                                  disabled={q.options.length <= 1}
                                  onClick={() =>
                                    updateQuestion(q.localId, {
                                      options: q.options.filter((o) => o.id !== opt.id),
                                    })
                                  }
                                >
                                  <Trash2 size={14} />
                                </button>
                              </div>
                            ))}
                            <div className="cf-option-toggles">
                              <button
                                type="button"
                                className="secondary-button"
                                onClick={() =>
                                  updateQuestion(q.localId, {
                                    options: [
                                      ...q.options,
                                      { id: makeOptionId(), label: `Option ${q.options.length + 1}` },
                                    ],
                                  })
                                }
                              >
                                <Plus size={13} aria-hidden /> Add option
                              </button>
                              <label className="cf-inline-check">
                                <input
                                  type="checkbox"
                                  checked={Boolean(q.validation_config.allow_other)}
                                  onChange={(e) =>
                                    updateQuestion(q.localId, {
                                      validation_config: {
                                        ...q.validation_config,
                                        allow_other: e.target.checked,
                                      },
                                    })
                                  }
                                />
                                <span>Allow &ldquo;Other&rdquo;</span>
                              </label>
                              <label className="cf-inline-check">
                                <input
                                  type="checkbox"
                                  checked={Boolean(q.validation_config.allow_unsure)}
                                  onChange={(e) =>
                                    updateQuestion(q.localId, {
                                      validation_config: {
                                        ...q.validation_config,
                                        allow_unsure: e.target.checked,
                                      },
                                    })
                                  }
                                />
                                <span>Allow &ldquo;Not decided yet&rdquo;</span>
                              </label>
                            </div>
                          </div>
                        )}

                        {q.question_type === 'number' && (
                          <div className="cf-settings-row">
                            <div className="cf-field">
                              <label>Min value</label>
                              <input
                                type="number"
                                className="cf-input"
                                value={q.validation_config.minimum ?? ''}
                                onChange={(e) =>
                                  updateQuestion(q.localId, {
                                    validation_config: {
                                      ...q.validation_config,
                                      minimum: e.target.value === '' ? null : Number(e.target.value),
                                    },
                                  })
                                }
                              />
                            </div>
                            <div className="cf-field">
                              <label>Max value</label>
                              <input
                                type="number"
                                className="cf-input"
                                value={q.validation_config.maximum ?? ''}
                                onChange={(e) =>
                                  updateQuestion(q.localId, {
                                    validation_config: {
                                      ...q.validation_config,
                                      maximum: e.target.value === '' ? null : Number(e.target.value),
                                    },
                                  })
                                }
                              />
                            </div>
                            <div className="cf-field">
                              <label>Unit (optional)</label>
                              <input
                                type="text"
                                className="cf-input"
                                maxLength={40}
                                placeholder="e.g. USD, weeks"
                                value={q.validation_config.unit ?? ''}
                                onChange={(e) =>
                                  updateQuestion(q.localId, {
                                    validation_config: {
                                      ...q.validation_config,
                                      unit: e.target.value || null,
                                    },
                                  })
                                }
                              />
                            </div>
                          </div>
                        )}

                        {q.question_type === 'date' && (
                          <div className="cf-settings-row">
                            <div className="cf-field">
                              <label>Earliest date</label>
                              <input
                                type="date"
                                className="cf-input"
                                value={q.validation_config.min_date ?? ''}
                                onChange={(e) =>
                                  updateQuestion(q.localId, {
                                    validation_config: {
                                      ...q.validation_config,
                                      min_date: e.target.value || null,
                                    },
                                  })
                                }
                              />
                            </div>
                            <div className="cf-field">
                              <label>Latest date</label>
                              <input
                                type="date"
                                className="cf-input"
                                value={q.validation_config.max_date ?? ''}
                                onChange={(e) =>
                                  updateQuestion(q.localId, {
                                    validation_config: {
                                      ...q.validation_config,
                                      max_date: e.target.value || null,
                                    },
                                  })
                                }
                              />
                            </div>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          ) : (
            <div className="cf-builder-preview">
              <div className="cf-preview-banner" role="status">
                <Eye size={15} aria-hidden />
                <span>Preview mode — interactive only. Responses are not saved or submitted.</span>
              </div>
              <div className="cf-preview-surface">
                <h3>{title || 'Untitled Clarification Form'}</h3>
                {description && <p className="cf-preview-desc">{description}</p>}
                {briefSummary && (
                  <details className="cf-summary-details">
                    <summary>Project brief summary</summary>
                    <p>{briefSummary}</p>
                  </details>
                )}
                <div className="cf-preview-questions">
                  {previewQuestions.map((q, idx) => (
                    <ClarificationQuestionRenderer
                      key={q.id}
                      question={q}
                      index={idx}
                      value={previewAnswers[q.id]}
                      error={previewErrors[q.id]}
                      onChange={(val) => {
                        setPreviewAnswers((prev) => ({ ...prev, [q.id]: val }))
                        setPreviewErrors((prev) => {
                          if (!prev[q.id]) return prev
                          const next = { ...prev }
                          delete next[q.id]
                          return next
                        })
                      }}
                    />
                  ))}
                </div>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => setPreviewErrors(validateAllAnswers(previewQuestions, previewAnswers))}
                >
                  Test validation
                </button>
              </div>
            </div>
          )}

          {confirmPublish && (
            <div className="cf-confirm-box" role="alertdialog" aria-label="Confirm form publication">
              <p>
                <strong>Publish this form?</strong> Once published, questions can no longer be edited.
              </p>
              <div className="cf-confirm-actions">
                <button
                  type="button"
                  className="secondary-button"
                  onClick={() => setConfirmPublish(false)}
                  disabled={publishing}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="primary-button"
                  onClick={() => void handlePublish()}
                  disabled={publishing}
                >
                  {publishing ? 'Publishing…' : 'Confirm & publish'}
                </button>
              </div>
            </div>
          )}

          <div className="cf-builder-footer">
            <button
              type="button"
              className="secondary-button"
              onClick={() => void saveDraft()}
              disabled={saving || publishing}
            >
              <Save size={15} aria-hidden /> {saving ? 'Saving…' : 'Save draft'}
            </button>
            <button
              type="button"
              className="primary-button"
              onClick={() => {
                const err = validateBuilder()
                if (err) {
                  setError(err)
                  return
                }
                setConfirmPublish(true)
              }}
              disabled={saving || publishing || questions.length === 0}
            >
              <Send size={15} aria-hidden /> Publish form
            </button>
          </div>
        </div>
      )}
    </Modal>
  )
}
