import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../lib/auth'

export function ForgotPasswordPage() {
  const { requestPasswordReset } = useAuth()
  const [email, setEmail] = useState('')
  const [emailError, setEmailError] = useState('')
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    if (!email.trim()) {
      setEmailError('Email is required.')
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setEmailError('Enter a valid email address.')
      return
    }
    setEmailError('')
    setSubmitting(true)
    try {
      await requestPasswordReset(email.trim())
      setSubmitted(true)
    } catch (err) {
      setFormError((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="auth-shell">
      <div className="auth-card card">
        <Link to="/app" className="wordmark auth-wordmark"><span>Brief</span><strong>Ready</strong></Link>
        <h1 className="auth-title">Reset password</h1>

        {formError && <div role="alert" className="message-banner error-banner">{formError}</div>}

        {submitted ? (
          <div className="auth-status-block">
            <div role="status" className="message-banner success-banner">
              If an account exists for that email address, a password reset link is on its way.
            </div>
            <Link to="/login" className="primary-button auth-submit auth-cta-link">Back to login</Link>
          </div>
        ) : (
          <>
            <form onSubmit={handleSubmit} className="auth-form" noValidate>
              <div className="field">
                <label htmlFor="forgot-email">Email</label>
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  aria-invalid={!!emailError}
                />
                {emailError && <small className="field-error">{emailError}</small>}
              </div>

              <button type="submit" className="primary-button auth-submit" disabled={submitting}>
                {submitting && <span className="button-spinner" />}
                {submitting ? 'Sending link…' : 'Send reset link'}
              </button>
            </form>

            <p className="auth-footer">
              Remembered it? <Link to="/login">Log in</Link>
            </p>
          </>
        )}
      </div>
    </main>
  )
}
