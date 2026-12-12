import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../../lib/auth'

function passwordStrength(value: string): { label: string; tone: 'weak' | 'fair' | 'strong' } | null {
  if (!value) return null
  if (value.length < 8) return { label: `${8 - value.length} more character${8 - value.length === 1 ? '' : 's'} needed (min 8)`, tone: 'weak' }
  const classes = [/[a-z]/.test(value), /[A-Z]/.test(value), /\d/.test(value), /[^A-Za-z0-9]/.test(value)].filter(Boolean).length
  if (value.length >= 12 && classes >= 3) return { label: 'Strong password', tone: 'strong' }
  return { label: 'Meets minimum length — add numbers or symbols for extra strength', tone: 'fair' }
}

export function SignupPage() {
  const { signup, loginWithGoogle, resendVerification } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [verificationSent, setVerificationSent] = useState(false)
  const [resentNotice, setResentNotice] = useState('')

  const strength = passwordStrength(password)

  function validate(): boolean {
    const next: { email?: string; password?: string } = {}
    if (!email.trim()) next.email = 'Email is required.'
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) next.email = 'Enter a valid email address.'
    if (!password) next.password = 'Password is required.'
    else if (password.length < 8) next.password = 'Password must be at least 8 characters.'
    setFieldErrors(next)
    return Object.keys(next).length === 0
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    if (!validate()) return
    setSubmitting(true)
    try {
      await signup(email.trim(), password, displayName.trim() || undefined)
      setVerificationSent(true)
    } catch (err) {
      setFormError((err as Error).message)
    } finally {
      setSubmitting(false)
    }
  }

  async function handleResend() {
    setFormError('')
    setResentNotice('')
    try {
      await resendVerification(email.trim())
      setResentNotice('Sent another verification link.')
    } catch (err) {
      setFormError((err as Error).message)
    }
  }

  return (
    <main className="auth-shell">
      <div className="auth-card card">
        <Link to="/app" className="wordmark auth-wordmark"><span>Brief</span><strong>Ready</strong></Link>
        <h1 className="auth-title">Create your account</h1>

        {formError && <div role="alert" className="message-banner error-banner">{formError}</div>}

        {verificationSent ? (
          <div className="auth-status-block">
            <div role="status" className="message-banner success-banner">
              Check <strong>{email.trim()}</strong> for a verification link to finish signing up.
            </div>
            {resentNotice && <p className="muted-note">{resentNotice}</p>}
            <div className="auth-status-actions">
              <button type="button" className="secondary-button" onClick={() => void handleResend()}>
                Resend link
              </button>
              <Link to="/login" className="primary-button auth-cta-link">Go to login</Link>
            </div>
          </div>
        ) : (
          <>
            <form onSubmit={handleSubmit} className="auth-form" noValidate>
              <div className="field">
                <label htmlFor="signup-email">Email</label>
                <input
                  id="signup-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  aria-invalid={!!fieldErrors.email}
                />
                {fieldErrors.email && <small className="field-error">{fieldErrors.email}</small>}
              </div>

              <div className="field">
                <label htmlFor="signup-password">Password</label>
                <input
                  id="signup-password"
                  type="password"
                  autoComplete="new-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  aria-invalid={!!fieldErrors.password}
                />
                {fieldErrors.password ? (
                  <small className="field-error">{fieldErrors.password}</small>
                ) : (
                  strength && <small className={`password-hint tone-${strength.tone}`}>{strength.label}</small>
                )}
              </div>

              <div className="field">
                <label htmlFor="signup-name">Display name <span className="field-optional">(optional)</span></label>
                <input
                  id="signup-name"
                  type="text"
                  autoComplete="name"
                  maxLength={120}
                  value={displayName}
                  onChange={(event) => setDisplayName(event.target.value)}
                />
              </div>

              <button type="submit" className="primary-button auth-submit" disabled={submitting}>
                {submitting && <span className="button-spinner" />}
                {submitting ? 'Creating account…' : 'Sign up'}
              </button>
            </form>

            <div className="auth-divider"><span>or</span></div>

            <button type="button" className="secondary-button auth-google" onClick={loginWithGoogle} disabled={submitting}>
              Continue with Google
            </button>

            <p className="auth-footer">
              Already have an account? <Link to="/login">Log in</Link>
            </p>
          </>
        )}
      </div>
    </main>
  )
}
