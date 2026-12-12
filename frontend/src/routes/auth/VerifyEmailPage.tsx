import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../lib/auth'

export function VerifyEmailPage() {
  const { verifyEmail } = useAuth()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')?.trim() ?? ''
  const [status, setStatus] = useState<'verifying' | 'success' | 'error'>(() =>
    token ? 'verifying' : 'error',
  )
  const [errorMessage, setErrorMessage] = useState(() =>
    token ? '' : 'Missing verification token.',
  )
  const attemptedTokenRef = useRef<string | null>(null)

  useEffect(() => {
    if (!token || attemptedTokenRef.current === token) return
    attemptedTokenRef.current = token
    verifyEmail(token)
      .then(() => {
        setStatus('success')
      })
      .catch((err: Error) => {
        setErrorMessage(err.message)
        setStatus('error')
      })
  }, [token, verifyEmail])

  return (
    <main className="auth-shell">
      <div className="auth-card card">
        <Link to="/app" className="wordmark auth-wordmark"><span>Brief</span><strong>Ready</strong></Link>
        <h1 className="auth-title">Email verification</h1>

        {status === 'verifying' && (
          <p role="status" className="muted-note">
            <span className="button-spinner" /> Verifying your email…
          </p>
        )}

        {status === 'success' && (
          <div className="auth-status-block">
            <div role="status" className="message-banner success-banner">
              Your email is verified and you are now signed in.
            </div>
            <Link to="/app" className="primary-button auth-submit auth-cta-link">
              Open workspace
            </Link>
          </div>
        )}

        {status === 'error' && (
          <div className="auth-status-block">
            <div role="alert" className="message-banner error-banner">
              {errorMessage || 'Verification link is invalid or expired.'}
            </div>
            <div className="auth-status-actions">
              <Link to="/login" className="secondary-button auth-cta-link">Back to login</Link>
              <Link to="/app" className="primary-button auth-cta-link">Continue to workspace</Link>
            </div>
          </div>
        )}
      </div>
    </main>
  )
}
