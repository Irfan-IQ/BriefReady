import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { BrandMark } from '../components/BrandMark'
import { ClarificationQuestionRenderer } from '../components/ClarificationQuestionRenderer'
import { ApiHttpError } from '../lib/api'
import { publicClarificationFormApi } from '../lib/clarificationFormApi'
import { isAnswered, validateAllAnswers } from '../lib/clarificationValidation'
import type {
  ClarificationAnswerValue,
  PublicFormResponse,
  SubmissionRequest,
} from '../types/clarificationForm'

function generateIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return `idem_${Date.now()}_${Math.random().toString(36).slice(2, 12)}`
}

export function PublicClarificationPage() {
  const { token = '' } = useParams()
  const [form, setForm] = useState<PublicFormResponse | null>(null)
  const [loading, setLoading] = useState(Boolean(token))
  const [loadError, setLoadError] = useState<'unavailable' | 'rate_limited' | 'network' | ''>(
    token ? '' : 'unavailable',
  )

  const [respondentName, setRespondentName] = useState('')
  const [respondentEmail, setRespondentEmail] = useState('')
  const [answers, setAnswers] = useState<Record<string, ClarificationAnswerValue>>({})
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})
  const [submitError, setSubmitError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  // Stable idempotency key per logical payload
  const idempotencyRef = useRef<{ payloadHash: string; key: string } | null>(null)

  useEffect(() => {
    if (!token) return
    const controller = new AbortController()

    publicClarificationFormApi
      .getPublicForm(token, controller.signal)
      .then((data) => {
        setForm(data)
        setLoading(false)
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        if (err instanceof ApiHttpError) {
          if (err.status === 429) {
            setLoadError('rate_limited')
          } else {
            setLoadError('unavailable')
          }
        } else {
          setLoadError('network')
        }
        setLoading(false)
      })

    return () => controller.abort()
  }, [token])

  const orderedQuestions = useMemo(
    () => (form ? [...form.questions].sort((a, b) => a.display_order - b.display_order) : []),
    [form],
  )

  const requiredQuestions = useMemo(
    () => orderedQuestions.filter((q) => q.required),
    [orderedQuestions],
  )

  const completedRequiredCount = useMemo(
    () => requiredQuestions.filter((q) => isAnswered(q, answers[q.id])).length,
    [requiredQuestions, answers],
  )

  const progressPct =
    requiredQuestions.length > 0
      ? Math.round((completedRequiredCount / requiredQuestions.length) * 100)
      : 100

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!form || submitting) return

    const errors = validateAllAnswers(orderedQuestions, answers)
    setFieldErrors(errors)
    if (Object.keys(errors).length > 0) {
      const firstInvalid = orderedQuestions.find((q) => errors[q.id])
      if (firstInvalid) {
        const el = document.querySelector(`[data-question-id="${firstInvalid.id}"]`)
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' })
          const focusable = el.querySelector<HTMLElement>('input, textarea, select')
          focusable?.focus()
        }
      }
      setSubmitError('Please review the highlighted questions before submitting.')
      return
    }

    setSubmitError('')
    setSubmitting(true)

    const payloadCore = {
      answers,
      respondent_name: respondentName.trim() || null,
      respondent_email: respondentEmail.trim() || null,
    }
    const payloadHash = JSON.stringify(payloadCore)
    if (!idempotencyRef.current || idempotencyRef.current.payloadHash !== payloadHash) {
      idempotencyRef.current = {
        payloadHash,
        key: generateIdempotencyKey(),
      }
    }

    const requestBody: SubmissionRequest = {
      ...payloadCore,
      idempotency_key: idempotencyRef.current.key,
    }

    try {
      await publicClarificationFormApi.submitPublicForm(token, requestBody)
      setSubmitted(true)
    } catch (err) {
      if (err instanceof ApiHttpError) {
        if (err.status === 429) {
          setSubmitError('Too many requests. Please wait a moment and try again.')
        } else if (err.status === 404 || err.status === 410) {
          setSubmitError('This form is no longer accepting responses.')
        } else {
          setSubmitError(err.message || 'Unable to submit your responses. Please check your answers.')
        }
      } else {
        setSubmitError('Network error while submitting. Your answers are preserved — please try again.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="cf-public-page">
      <header className="cf-public-header">
        <div className="cf-public-brand">
          <BrandMark />
        </div>
      </header>

      <main className="cf-public-main">
        {loading ? (
          <div className="cf-public-state-card">
            <span className="button-spinner" aria-hidden />
            <p>Loading clarification form…</p>
          </div>
        ) : loadError === 'unavailable' ? (
          <div className="cf-public-state-card">
            <AlertCircle size={32} className="cf-state-icon muted" aria-hidden />
            <h1>Form unavailable</h1>
            <p>This form is no longer available. Please contact the person who shared it with you.</p>
          </div>
        ) : loadError === 'rate_limited' ? (
          <div className="cf-public-state-card">
            <AlertCircle size={32} className="cf-state-icon muted" aria-hidden />
            <h1>Too many requests</h1>
            <p>Please wait a moment and refresh the page to try again.</p>
          </div>
        ) : loadError === 'network' ? (
          <div className="cf-public-state-card">
            <AlertCircle size={32} className="cf-state-icon muted" aria-hidden />
            <h1>Connection issue</h1>
            <p>We could not load this form. Please check your internet connection and try again.</p>
            <button type="button" className="primary-button" onClick={() => window.location.reload()}>
              <RefreshCw size={15} aria-hidden /> Retry
            </button>
          </div>
        ) : submitted ? (
          <div className="cf-public-state-card cf-public-thanks">
            <CheckCircle2 size={42} className="cf-state-icon success" aria-hidden />
            <h1>Thank you for your response!</h1>
            <p>Your answers have been submitted to the project owner.</p>
          </div>
        ) : form ? (
          <form className="cf-public-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
            <div className="cf-public-intro-card">
              <h1>{form.title}</h1>
              {form.description && <p className="cf-public-desc">{form.description}</p>}
              {form.brief_summary && (
                <details className="cf-summary-details">
                  <summary>Project brief summary</summary>
                  <p>{form.brief_summary}</p>
                </details>
              )}
              <p className="cf-public-instruction">
                Answer the questions below to help clarify your project requirements.
              </p>

              {requiredQuestions.length > 0 && (
                <div className="cf-progress-wrap" aria-label="Form completion progress">
                  <div className="cf-progress-text">
                    <span>
                      {completedRequiredCount} of {requiredQuestions.length} required question
                      {requiredQuestions.length === 1 ? '' : 's'} answered
                    </span>
                    <span>{progressPct}%</span>
                  </div>
                  <div className="cf-progress-track">
                    <div className="cf-progress-fill" style={{ width: `${progressPct}%` }} />
                  </div>
                </div>
              )}
            </div>

            <div className="cf-public-respondent-card">
              <h2>Your details (optional)</h2>
              <div className="cf-settings-row">
                <div className="cf-field">
                  <label htmlFor="cf-resp-name">Name (optional)</label>
                  <input
                    id="cf-resp-name"
                    type="text"
                    className="cf-input"
                    maxLength={200}
                    placeholder="Your name"
                    value={respondentName}
                    onChange={(e) => setRespondentName(e.target.value)}
                  />
                </div>
                <div className="cf-field">
                  <label htmlFor="cf-resp-email">Email (optional)</label>
                  <input
                    id="cf-resp-email"
                    type="email"
                    className="cf-input"
                    maxLength={254}
                    placeholder="you@company.com"
                    value={respondentEmail}
                    onChange={(e) => setRespondentEmail(e.target.value)}
                  />
                </div>
              </div>
            </div>

            <div className="cf-public-questions">
              {orderedQuestions.map((q, idx) => (
                <ClarificationQuestionRenderer
                  key={q.id}
                  question={q}
                  index={idx}
                  value={answers[q.id]}
                  error={fieldErrors[q.id]}
                  disabled={submitting}
                  onChange={(val) => {
                    setAnswers((prev) => ({ ...prev, [q.id]: val }))
                    setFieldErrors((prev) => {
                      if (!prev[q.id]) return prev
                      const next = { ...prev }
                      delete next[q.id]
                      return next
                    })
                  }}
                />
              ))}
            </div>

            {submitError && (
              <p className="br-inline-error" role="alert">
                {submitError}
              </p>
            )}

            <div className="cf-public-submit-bar">
              <button type="submit" className="primary-button cf-submit-btn" disabled={submitting}>
                {submitting ? 'Submitting responses…' : 'Submit responses'}
              </button>
            </div>
          </form>
        ) : null}
      </main>
    </div>
  )
}
