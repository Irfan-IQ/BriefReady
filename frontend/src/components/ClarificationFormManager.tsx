import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ArrowLeft,
  CheckCircle2,
  Copy,
  Edit3,
  Eye,
  Lock,
  RefreshCw,
  ShieldOff,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { Modal } from './Modal'
import { clarificationFormApi } from '../lib/clarificationFormApi'
import { isChoiceAnswer } from '../lib/clarificationValidation'
import type {
  ApplyPreviewResponse,
  ApplySubmissionResponse,
  ClarificationAnswerValue,
  ClarificationFormSource,
  DeveloperSubmissionResponse,
  FormResponse,
  FormSummary,
  PublishResponse,
  QuestionResponse,
} from '../types/clarificationForm'

interface Props {
  open: boolean
  onClose: () => void
  source: ClarificationFormSource
  chatId?: string
  onEditDraft: (formId: string) => void
  onApplied?: () => void
}

function getDisplayStatus(form: FormSummary): {
  label: string
  tone: 'draft' | 'published' | 'closed' | 'expired' | 'revoked'
} {
  if (form.status === 'published' && form.expires_at && new Date(form.expires_at) <= new Date()) {
    return { label: 'Expired', tone: 'expired' }
  }
  switch (form.status) {
    case 'draft':
      return { label: 'Draft', tone: 'draft' }
    case 'published':
      return { label: 'Published', tone: 'published' }
    case 'closed':
      return { label: 'Closed', tone: 'closed' }
    case 'revoked':
      return { label: 'Revoked', tone: 'revoked' }
  }
}

function formatAnswerValue(question: QuestionResponse, value: ClarificationAnswerValue | undefined): string {
  if (value === undefined || value === null) return 'Not answered'
  switch (question.question_type) {
    case 'single_choice':
    case 'multiple_choice': {
      if (!isChoiceAnswer(value) || value.selected.length === 0) return 'Not answered'
      if (value.selected.includes('__unsure__')) return 'Not decided yet'
      const labelMap = new Map(question.options.map((o) => [o.id, o.label]))
      const parts = value.selected.map((id) => {
        if (id === '__other__') {
          return value.other_text ? `Other: ${value.other_text}` : 'Other'
        }
        return labelMap.get(id) ?? id
      })
      return parts.join(', ')
    }
    case 'number': {
      if (typeof value !== 'number') return 'Not answered'
      const unit = question.validation_config?.unit
      return unit ? `${value} ${unit}` : String(value)
    }
    case 'boolean':
      if (value === true) return 'Yes'
      if (value === false) return 'No'
      return 'Not answered'
    case 'date':
      return typeof value === 'string' && value ? value : 'Not answered'
    case 'short_text':
    case 'long_text':
      return typeof value === 'string' && value.trim() ? value : 'Not answered'
  }
}

export function ClarificationFormManager({
  open,
  onClose,
  source,
  chatId,
  onEditDraft,
  onApplied,
}: Props) {
  const isStandalone = source.kind === 'chat'
  const [forms, setForms] = useState<FormSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busyId, setBusyId] = useState<string | null>(null)

  // Ephemeral rotated link
  const [rotatedLink, setRotatedLink] = useState<{ formId: string; url: string } | null>(null)

  // Selected form for responses view
  const [activeForm, setActiveForm] = useState<FormResponse | null>(null)
  const [submissions, setSubmissions] = useState<DeveloperSubmissionResponse[]>([])
  const [selectedSub, setSelectedSub] = useState<DeveloperSubmissionResponse | null>(null)
  const [devNote, setDevNote] = useState('')
  const [savingReview, setSavingReview] = useState(false)

  // Option B Apply workflow
  const [applyPreview, setApplyPreview] = useState<ApplyPreviewResponse | null>(null)
  const [selectedApplyQIds, setSelectedApplyQIds] = useState<Set<string>>(new Set())
  const [applying, setApplying] = useState(false)
  const [applyResult, setApplyResult] = useState<ApplySubmissionResponse | null>(null)

  const loadForms = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const list = await clarificationFormApi.listFormsForSource(source)
      setForms(list)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load clarification forms.')
    } finally {
      setLoading(false)
    }
  }, [source])

  useEffect(() => {
    if (!open) return
    void Promise.resolve().then(() => {
      setActiveForm(null)
      setSelectedSub(null)
      setRotatedLink(null)
      setNotice('')
      setApplyPreview(null)
      setApplyResult(null)
      void loadForms()
    })
  }, [open, loadForms])

  async function openResponses(formId: string) {
    setBusyId(formId)
    setError('')
    try {
      const [form, subs] = await Promise.all([
        clarificationFormApi.getForm(formId),
        clarificationFormApi.listSubmissions(formId),
      ])
      setActiveForm(form)
      setSubmissions(subs)
      setSelectedSub(subs[0] ?? null)
      setDevNote(subs[0]?.developer_note ?? '')
      setApplyPreview(null)
      setApplyResult(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load form responses.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleRotateToken(formId: string) {
    const ok = window.confirm(
      'Generate a replacement link? This will immediately invalidate the previously shared link.',
    )
    if (!ok) return
    setBusyId(formId)
    setError('')
    try {
      const res: PublishResponse = await clarificationFormApi.rotateToken(formId)
      const url =
        res.share_url && /^https?:\/\//i.test(res.share_url)
          ? res.share_url
          : `${window.location.origin}/clarification/${res.public_token}`
      setRotatedLink({ formId, url })
      setNotice('New share link generated. The previous link is no longer valid.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to rotate link.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleCloseForm(formId: string) {
    if (!window.confirm('Close this form? Clients will no longer be able to submit responses.')) return
    setBusyId(formId)
    setError('')
    try {
      await clarificationFormApi.closeForm(formId)
      await loadForms()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to close form.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleRevokeForm(formId: string) {
    if (!window.confirm('Revoke access to this form? The share link will stop working immediately.')) return
    setBusyId(formId)
    setError('')
    try {
      await clarificationFormApi.revokeForm(formId)
      await loadForms()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to revoke form.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleDeleteDraft(formId: string) {
    if (!window.confirm('Delete this draft form? This cannot be undone.')) return
    setBusyId(formId)
    setError('')
    try {
      await clarificationFormApi.deleteForm(formId)
      await loadForms()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete draft.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleDuplicateDraft(formId: string) {
    setBusyId(formId)
    setError('')
    try {
      await clarificationFormApi.duplicateForm(formId)
      await loadForms()
      setNotice('Draft duplicated.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to duplicate draft.')
    } finally {
      setBusyId(null)
    }
  }

  async function handleSaveReview(status: 'unreviewed' | 'reviewed') {
    if (!activeForm || !selectedSub) return
    setSavingReview(true)
    setError('')
    try {
      const updated = await clarificationFormApi.reviewSubmission(activeForm.id, selectedSub.id, {
        review_status: status,
        developer_note: devNote.trim() || null,
      })
      setSubmissions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)))
      setSelectedSub(updated)
      setNotice(status === 'reviewed' ? 'Marked as reviewed.' : 'Marked as unreviewed.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to update review status.')
    } finally {
      setSavingReview(false)
    }
  }

  async function handleLoadApplyPreview() {
    if (!activeForm || !selectedSub) return
    setError('')
    setApplyResult(null)
    try {
      const preview = await clarificationFormApi.applyPreview(activeForm.id, selectedSub.id, {})
      setApplyPreview(preview)
      setSelectedApplyQIds(
        new Set(preview.items.filter((i) => i.meaningful).map((i) => i.question_id)),
      )
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to preview Option B application.')
    }
  }

  async function handleApplySelected() {
    if (!activeForm || !selectedSub || !applyPreview || selectedApplyQIds.size === 0) return
    setApplying(true)
    setError('')
    try {
      const res = await clarificationFormApi.applySubmission(activeForm.id, selectedSub.id, {
        question_ids: Array.from(selectedApplyQIds),
        request_token: `apply_${selectedSub.id}_${Date.now()}`,
        expected_ledger_fingerprint: applyPreview.ledger_fingerprint,
        chat_id: chatId ?? null,
      })
      setApplyResult(res)
      onApplied?.()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to apply selected answers.')
    } finally {
      setApplying(false)
    }
  }

  const orderedQuestions = useMemo(
    () => (activeForm ? [...activeForm.questions].sort((a, b) => a.display_order - b.display_order) : []),
    [activeForm],
  )

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="wide"
      title={activeForm ? `Responses: ${activeForm.title}` : 'Client Clarification Forms'}
      subtitle={
        activeForm
          ? (isStandalone
              ? 'Review client answers submitted for this standalone chat.'
              : 'Review client answers and apply verified clarifications to your project.')
          : (isStandalone
              ? 'Manage draft and published clarification forms for this standalone chat.'
              : 'Manage draft and published clarification forms for this project.')
      }
    >
      {error && <p className="br-inline-error" role="alert">{error}</p>}
      {notice && <p className="br-inline-notice" role="status">{notice}</p>}

      {activeForm ? (
        <div className="cf-responses-view">
          <button
            type="button"
            className="secondary-button cf-back-btn"
            onClick={() => {
              setActiveForm(null)
              setSelectedSub(null)
              setApplyPreview(null)
              setApplyResult(null)
            }}
          >
            <ArrowLeft size={14} aria-hidden /> Back to all forms
          </button>

          {submissions.length === 0 ? (
            <p className="br-empty">No client responses have been submitted yet.</p>
          ) : (
            <div className="cf-responses-layout">
              <aside className="cf-submissions-list" aria-label="Submitted responses">
                {submissions.map((sub) => (
                  <button
                    key={sub.id}
                    type="button"
                    className={`cf-submission-item${selectedSub?.id === sub.id ? ' active' : ''}`}
                    onClick={() => {
                      setSelectedSub(sub)
                      setDevNote(sub.developer_note ?? '')
                      setApplyPreview(null)
                      setApplyResult(null)
                    }}
                  >
                    <strong>{sub.respondent_name || 'Anonymous respondent'}</strong>
                    <small>{new Date(sub.submitted_at).toLocaleString()}</small>
                    <span className={`cf-status-pill ${sub.review_status}`}>
                      {sub.review_status === 'reviewed' ? 'Reviewed' : 'Unreviewed'}
                    </span>
                  </button>
                ))}
              </aside>

              {selectedSub && (
                <div className="cf-submission-detail">
                  <div className="cf-submission-meta">
                    <div>
                      <h3>{selectedSub.respondent_name || 'Anonymous respondent'}</h3>
                      {selectedSub.respondent_email && <p>{selectedSub.respondent_email}</p>}
                      <small>Submitted {new Date(selectedSub.submitted_at).toLocaleString()}</small>
                    </div>
                    <span className={`cf-status-pill ${selectedSub.review_status}`}>
                      {selectedSub.review_status === 'reviewed' ? 'Reviewed' : 'Unreviewed'}
                    </span>
                  </div>

                  <div className="cf-answers-list">
                    {orderedQuestions.map((q, idx) => (
                      <div key={q.id} className="cf-answer-row">
                        <div className="cf-answer-q">
                          <span className="cf-question-num">Q{idx + 1}</span>
                          <strong>{q.question_text}</strong>
                        </div>
                        <p className="cf-answer-val">
                          {formatAnswerValue(q, selectedSub.answers[q.id])}
                        </p>
                      </div>
                    ))}
                  </div>

                  <div className="cf-review-box">
                    <label htmlFor="cf-dev-note">Private review notes</label>
                    <textarea
                      id="cf-dev-note"
                      className="cf-textarea"
                      rows={2}
                      value={devNote}
                      placeholder="Add internal notes about this response..."
                      onChange={(e) => setDevNote(e.target.value)}
                    />
                    <div className="cf-review-actions">
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={savingReview}
                        onClick={() =>
                          void handleSaveReview(
                            selectedSub.review_status === 'reviewed' ? 'unreviewed' : 'reviewed',
                          )
                        }
                      >
                        <CheckCircle2 size={14} aria-hidden />
                        {selectedSub.review_status === 'reviewed'
                          ? 'Mark unreviewed'
                          : 'Mark as reviewed'}
                      </button>
                      {!isStandalone && (
                        <button
                          type="button"
                          className="primary-button"
                          onClick={() => void handleLoadApplyPreview()}
                        >
                          <Sparkles size={14} aria-hidden /> Review & apply to project
                        </button>
                      )}
                    </div>
                    {isStandalone && (
                      <p className="cf-help-text">
                        Standalone chats do not have a project requirement ledger. You can review and save notes on client responses here.
                      </p>
                    )}
                  </div>

                  {applyPreview && (
                    <div className="cf-apply-panel">
                      <h4>Apply clarifications to Option B</h4>
                      {!applyPreview.eligible && applyPreview.eligibility_reasons.length > 0 && (
                        <p className="br-inline-error">
                          {applyPreview.eligibility_reasons.join(' ')}
                        </p>
                      )}
                      {applyPreview.warnings.length > 0 && (
                        <p className="br-inline-notice">{applyPreview.warnings.join(' ')}</p>
                      )}
                      <div className="cf-apply-items">
                        {applyPreview.items.map((item) => (
                          <label key={item.question_id} className="cf-apply-item">
                            <input
                              type="checkbox"
                              checked={selectedApplyQIds.has(item.question_id)}
                              disabled={!item.meaningful || applying}
                              onChange={(e) => {
                                setSelectedApplyQIds((prev) => {
                                  const next = new Set(prev)
                                  if (e.target.checked) next.add(item.question_id)
                                  else next.delete(item.question_id)
                                  return next
                                })
                              }}
                            />
                            <div>
                              <strong>{item.question_text}</strong>
                              <p>{item.rendered_response}</p>
                              <small>
                                Linkage: {item.linkage_status}
                                {item.unresolved_reason ? ` · ${item.unresolved_reason}` : ''}
                              </small>
                            </div>
                          </label>
                        ))}
                      </div>
                      <button
                        type="button"
                        className="primary-button"
                        disabled={!applyPreview.eligible || selectedApplyQIds.size === 0 || applying}
                        onClick={() => void handleApplySelected()}
                      >
                        {applying ? 'Applying…' : 'Apply selected answers'}
                      </button>
                      {applyResult && (
                        <div className="cf-apply-result" role="status">
                          <strong>Applied ({applyResult.status})</strong>
                          <p>
                            Applied {applyResult.applied_question_ids.length} answer(s).
                            {applyResult.requirements_resolved.length > 0 &&
                              ` Resolved ${applyResult.requirements_resolved.length} requirement(s).`}
                          </p>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="cf-manager-list">
          {rotatedLink && (
            <div className="cf-share-box">
              <input
                type="text"
                readOnly
                aria-label="Replacement shareable link"
                className="cf-input cf-share-input"
                value={rotatedLink.url}
                onFocus={(e) => e.currentTarget.select()}
              />
              <button
                type="button"
                className="primary-button"
                onClick={() => void navigator.clipboard.writeText(rotatedLink.url)}
              >
                <Copy size={14} aria-hidden /> Copy link
              </button>
            </div>
          )}

          {loading ? (
            <p className="cf-builder-loading">Loading forms…</p>
          ) : forms.length === 0 ? (
            <p className="br-empty">
              {isStandalone
                ? 'No clarification forms have been created for this chat yet.'
                : 'No clarification forms have been created for this project yet.'}
            </p>
          ) : (
            forms.map((form) => {
              const status = getDisplayStatus(form)
              const isBusy = busyId === form.id
              return (
                <div key={form.id} className="cf-manager-card">
                  <div className="cf-manager-card-main">
                    <div className="cf-manager-title-row">
                      <strong>{form.title}</strong>
                      <span className={`cf-status-pill ${status.tone}`}>{status.label}</span>
                    </div>
                    <div className="cf-manager-meta">
                      <span>{form.submission_count} response{form.submission_count === 1 ? '' : 's'}</span>
                      {form.published_at && (
                        <span>Published {new Date(form.published_at).toLocaleDateString()}</span>
                      )}
                      {form.expires_at && (
                        <span>Expires {new Date(form.expires_at).toLocaleDateString()}</span>
                      )}
                    </div>
                  </div>
                  <div className="cf-manager-actions">
                    {form.status === 'draft' ? (
                      <>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={isBusy}
                          onClick={() => {
                            onClose()
                            onEditDraft(form.id)
                          }}
                        >
                          <Edit3 size={14} aria-hidden /> Continue editing
                        </button>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={isBusy}
                          onClick={() => void handleDuplicateDraft(form.id)}
                        >
                          <Copy size={14} aria-hidden /> Duplicate
                        </button>
                        <button
                          type="button"
                          className="cf-icon-btn danger"
                          aria-label={`Delete draft ${form.title}`}
                          disabled={isBusy}
                          onClick={() => void handleDeleteDraft(form.id)}
                        >
                          <Trash2 size={14} />
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={isBusy}
                          onClick={() => void openResponses(form.id)}
                        >
                          <Eye size={14} aria-hidden /> View responses
                        </button>
                        {form.status === 'published' && (
                          <>
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={isBusy}
                              onClick={() => void handleRotateToken(form.id)}
                            >
                              <RefreshCw size={14} aria-hidden /> Rotate link
                            </button>
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={isBusy}
                              onClick={() => void handleCloseForm(form.id)}
                            >
                              <Lock size={14} aria-hidden /> Close
                            </button>
                            <button
                              type="button"
                              className="secondary-button"
                              disabled={isBusy}
                              onClick={() => void handleRevokeForm(form.id)}
                            >
                              <ShieldOff size={14} aria-hidden /> Revoke
                            </button>
                          </>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}
    </Modal>
  )
}
