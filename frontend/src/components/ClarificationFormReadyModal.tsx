import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Check,
  Copy,
  ExternalLink,
  Eye,
  Lock,
  Settings2,
  Users,
  X,
} from 'lucide-react'
import { ClarificationQuestionRenderer } from './ClarificationQuestionRenderer'
import type {
  ClarificationAnswerValue,
  PublishResponse,
  QuestionResponse,
} from '../types/clarificationForm'

interface Props {
  open: boolean
  onClose: () => void
  published: PublishResponse | null
  sourceLabel: string
  onCustomize?: () => void
  onManageResponses?: () => void
}

function getShareUrl(pub: PublishResponse): string {
  if (pub.share_url && /^https?:\/\//i.test(pub.share_url)) {
    return pub.share_url
  }
  return `${window.location.origin}/clarification/${pub.public_token}`
}

function AnimatedCheckBadge() {
  return (
    <div className="cfr-check-badge" aria-hidden="true">
      <svg viewBox="0 0 52 52" className="cfr-check-svg">
        <circle className="cfr-check-circle" cx="26" cy="26" r="23" fill="none" />
        <path className="cfr-check-mark" fill="none" d="M15.5 27.5l6.8 6.8 14.5-15" />
      </svg>
    </div>
  )
}

export function ClarificationFormReadyModal({
  open,
  onClose,
  published,
  sourceLabel,
  onCustomize,
  onManageResponses,
}: Props) {
  const [closing, setClosing] = useState(false)
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState('')
  const [previewAnswers, setPreviewAnswers] = useState<Record<string, ClarificationAnswerValue>>({})

  const dialogRef = useRef<HTMLDivElement | null>(null)
  const copyBtnRef = useRef<HTMLButtonElement | null>(null)
  const urlInputRef = useRef<HTMLInputElement | null>(null)
  const copyTimerRef = useRef<number | null>(null)
  const closeTimerRef = useRef<number | null>(null)
  const prevFocusRef = useRef<HTMLElement | null>(null)
  const lastFormIdRef = useRef<string | null>(null)

  const formId = published?.id ?? null
  if (formId !== lastFormIdRef.current) {
    lastFormIdRef.current = formId
    if (Object.keys(previewAnswers).length > 0) setPreviewAnswers({})
    if (copied) setCopied(false)
    if (copyError) setCopyError('')
    if (closing) setClosing(false)
  }

  const orderedQuestions: QuestionResponse[] = useMemo(
    () => (published ? [...published.questions].sort((a, b) => a.display_order - b.display_order) : []),
    [published],
  )

  const triggerClose = useCallback(() => {
    if (closing) return
    const prefersReduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) {
      onClose()
      return
    }
    setClosing(true)
    closeTimerRef.current = window.setTimeout(() => {
      setClosing(false)
      onClose()
    }, 180)
  }, [closing, onClose])

  useEffect(() => {
    return () => {
      if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current)
      if (closeTimerRef.current) window.clearTimeout(closeTimerRef.current)
    }
  }, [])

  useEffect(() => {
    if (!open || !published) return
    prevFocusRef.current = document.activeElement as HTMLElement | null
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const focusId = window.setTimeout(() => {
      copyBtnRef.current?.focus()
    }, 40)

    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        triggerClose()
        return
      }
      if (event.key === 'Tab') {
        const items = Array.from(
          dialogRef.current?.querySelectorAll<HTMLElement>(
            'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]',
          ) ?? [],
        ).filter((node) => node.getClientRects().length > 0)
        const first = items[0]
        const last = items.at(-1)
        if (event.shiftKey && (document.activeElement === first || !dialogRef.current?.contains(document.activeElement))) {
          event.preventDefault()
          last?.focus()
        } else if (!event.shiftKey && (document.activeElement === last || !dialogRef.current?.contains(document.activeElement))) {
          event.preventDefault()
          first?.focus()
        }
      }
    }

    window.addEventListener('keydown', onKey)
    return () => {
      window.clearTimeout(focusId)
      window.removeEventListener('keydown', onKey)
      document.body.style.overflow = previousOverflow
      prevFocusRef.current?.focus?.()
    }
  }, [open, published, triggerClose])

  if (!open || !published) return null

  const shareUrl = getShareUrl(published)
  const questionCount = orderedQuestions.length
  const statusLabel = published.status.charAt(0).toUpperCase() + published.status.slice(1)

  async function handleCopy() {
    if (copyTimerRef.current) window.clearTimeout(copyTimerRef.current)
    setCopyError('')
    try {
      await navigator.clipboard.writeText(shareUrl)
      setCopied(true)
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 2400)
    } catch {
      urlInputRef.current?.focus()
      urlInputRef.current?.select()
      setCopyError('Clipboard access was blocked. Press Cmd/Ctrl+C to copy the selected link.')
    }
  }

  return createPortal(
    <div
      className={`cfr-backdrop${closing ? ' is-closing' : ''}`}
      onClick={triggerClose}
      role="presentation"
    >
      <div
        ref={dialogRef}
        className={`cfr-dialog${closing ? ' is-closing' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="cfr-dialog-title"
        onClick={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className="cfr-close-btn"
          aria-label="Close"
          onClick={triggerClose}
        >
          <X size={18} />
        </button>

        <div className="cfr-layout">
          {/* LEFT: Live Client Form Preview */}
          <section className="cfr-preview-pane" aria-label="Live client form preview">
            <div className="cfr-preview-toolbar">
              <div className="cfr-preview-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
              <div className="cfr-preview-address" title={shareUrl}>
                <Lock size={11} aria-hidden />
                <span>{shareUrl.replace(/^https?:\/\//, '')}</span>
              </div>
              <span className="cfr-preview-badge">
                <Eye size={12} aria-hidden /> Preview
              </span>
            </div>

            <div className="cfr-preview-scroll">
              <div className="cfr-preview-card">
                <header className="cfr-preview-head">
                  <div className="cfr-preview-eyebrow">
                    <span>{sourceLabel}</span>
                    <span className="cfr-dot-sep" aria-hidden>•</span>
                    <span>{questionCount} question{questionCount === 1 ? '' : 's'}</span>
                  </div>
                  <h3>{published.title}</h3>
                  {published.description && (
                    <p className="cfr-preview-desc">{published.description}</p>
                  )}
                  {published.brief_summary && (
                    <details className="cfr-preview-summary">
                      <summary>Project brief context</summary>
                      <p>{published.brief_summary}</p>
                    </details>
                  )}
                </header>

                <div className="cfr-preview-questions">
                  {orderedQuestions.map((q, idx) => (
                    <ClarificationQuestionRenderer
                      key={q.id}
                      question={q}
                      index={idx}
                      value={previewAnswers[q.id]}
                      onChange={(val) =>
                        setPreviewAnswers((prev) => ({ ...prev, [q.id]: val }))
                      }
                    />
                  ))}
                </div>

                <div className="cfr-preview-foot">
                  <span className="cfr-preview-note">
                    Interactive preview — selections here are not submitted or saved.
                  </span>
                </div>
              </div>
            </div>
          </section>

          {/* RIGHT: Share & Publish Panel */}
          <aside className="cfr-share-pane" aria-label="Share clarification form">
            <div className="cfr-share-top">
              <AnimatedCheckBadge />
              <div className="cfr-share-pill">Published &amp; live</div>
              <h2 id="cfr-dialog-title">Your form is ready to share!</h2>
              <p className="cfr-share-sub">
                Your client can open this link and submit answers without creating a BriefReady account.
              </p>
            </div>

            <div className="cfr-share-link-group">
              <label htmlFor="cfr-share-url-input" className="cfr-share-label">
                Shareable client link
              </label>
              <div className="cfr-url-field">
                <input
                  id="cfr-share-url-input"
                  ref={urlInputRef}
                  type="text"
                  readOnly
                  value={shareUrl}
                  onFocus={(e) => e.currentTarget.select()}
                  aria-label="Shareable client link"
                />
              </div>
              <button
                ref={copyBtnRef}
                type="button"
                className={`cfr-copy-btn${copied ? ' is-copied' : ''}`}
                onClick={() => void handleCopy()}
              >
                {copied ? <Check size={17} aria-hidden /> : <Copy size={17} aria-hidden />}
                <span>{copied ? 'Copied!' : 'Copy Link'}</span>
              </button>
              {copyError && (
                <p className="cfr-copy-error" role="alert">
                  {copyError}
                </p>
              )}
              <a
                href={shareUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="cfr-open-preview-btn"
              >
                <ExternalLink size={15} aria-hidden />
                <span>Open Client Preview</span>
              </a>
            </div>

            <dl className="cfr-summary-grid">
              <div>
                <dt>Questions</dt>
                <dd>{questionCount}</dd>
              </div>
              <div>
                <dt>Status</dt>
                <dd>
                  <span className="cfr-status-live">
                    <span className="cfr-status-dot" aria-hidden />
                    {statusLabel}
                  </span>
                </dd>
              </div>
              {published.expires_at && (
                <div className="cfr-summary-wide">
                  <dt>Expires</dt>
                  <dd>{new Date(published.expires_at).toLocaleString()}</dd>
                </div>
              )}
            </dl>

            <div className="cfr-secondary-actions">
              {onCustomize && (
                <button
                  type="button"
                  className="cfr-ghost-action"
                  onClick={() => {
                    onClose()
                    onCustomize()
                  }}
                >
                  <Settings2 size={14} aria-hidden />
                  <span>Customize Form</span>
                </button>
              )}
              {onManageResponses && (
                <button
                  type="button"
                  className="cfr-ghost-action"
                  onClick={() => {
                    onClose()
                    onManageResponses()
                  }}
                >
                  <Users size={14} aria-hidden />
                  <span>Manage Responses</span>
                </button>
              )}
            </div>
          </aside>
        </div>
      </div>
    </div>,
    document.body,
  )
}
