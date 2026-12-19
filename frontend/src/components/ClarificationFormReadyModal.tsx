import { useState } from 'react'
import { CheckCircle2, Copy, ExternalLink, Settings2, Users } from 'lucide-react'
import { Modal } from './Modal'
import type { PublishResponse } from '../types/clarificationForm'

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

export function ClarificationFormReadyModal({
  open,
  onClose,
  published,
  sourceLabel,
  onCustomize,
  onManageResponses,
}: Props) {
  const [copied, setCopied] = useState(false)
  const [copyError, setCopyError] = useState('')

  if (!published) return null
  const shareUrl = getShareUrl(published)
  const questionCount = published.questions.length

  async function handleCopy() {
    setCopyError('')
    try {
      await navigator.clipboard.writeText(shareUrl)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2500)
    } catch {
      setCopyError('Clipboard unavailable. Select and copy the link manually.')
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="wide"
      title="Your clarification form is ready!"
      subtitle="BriefReady has generated your client questionnaire from the conversation."
    >
      <div className="cf-publish-success">
        <div className="cf-publish-icon" aria-hidden>
          <CheckCircle2 size={36} />
        </div>

        <div className="cf-publish-meta">
          <span>
            <strong>Form:</strong> {published.title}
          </span>
          <span>
            <strong>Questions:</strong> {questionCount}
          </span>
          <span>
            <strong>Source:</strong> {sourceLabel}
          </span>
          {published.expires_at && (
            <span>
              <strong>Expires:</strong> {new Date(published.expires_at).toLocaleString()}
            </span>
          )}
        </div>

        <div className="cf-share-box">
          <input
            type="text"
            readOnly
            aria-label="Shareable clarification form link"
            className="cf-input cf-share-input"
            value={shareUrl}
            onFocus={(e) => e.currentTarget.select()}
          />
          <button
            type="button"
            className="primary-button"
            onClick={() => void handleCopy()}
          >
            <Copy size={15} aria-hidden />
            {copied ? 'Copied!' : 'Copy Shareable Link'}
          </button>
        </div>

        {copyError && <p className="br-inline-error" role="alert">{copyError}</p>}

        <p className="cf-publish-notice">
          Anyone with this link can respond without creating a BriefReady account.
        </p>

        <div className="cf-publish-actions">
          <a
            href={shareUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="secondary-button"
          >
            <ExternalLink size={15} aria-hidden /> Preview Client Form
          </a>
          {onCustomize && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                onClose()
                onCustomize()
              }}
            >
              <Settings2 size={15} aria-hidden /> Customize Form
            </button>
          )}
          {onManageResponses && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => {
                onClose()
                onManageResponses()
              }}
            >
              <Users size={15} aria-hidden /> Manage Responses
            </button>
          )}
          <button type="button" className="primary-button" onClick={onClose}>
            Done
          </button>
        </div>
      </div>
    </Modal>
  )
}
