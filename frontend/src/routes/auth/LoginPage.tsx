import { useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiHttpError } from '../../lib/api'
import { useAuth } from '../../lib/auth'

export function LoginPage() {
  const { login, loginWithGoogle, resendVerification } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const returnTo = (location.state as { from?: string } | null)?.from || '/app'
  const [searchParams] = useSearchParams()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ email?: string; password?: string }>({})
  const [formError, setFormError] = useState(() =>
    searchParams.get('error') === 'google_denied' ? 'Google sign-in was cancelled.' : '',
  )
  const [needsVerify, setNeedsVerify] = useState(false)
  const [resentNotice, setResentNotice] = useState('')
  const [submitting, setSubmitting] = useState(false)

  function validate(): boolean {
    const next: { email?: string; password?: string } = {}
    if (!email.trim()) next.email = 'Email is required.'
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) next.email = 'Enter a valid email address.'
    if (!password) next.password = 'Password is required.'
    setFieldErrors(next)
    return Object.keys(next).length === 0
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    setNeedsVerify(false)
    setResentNotice('')
    if (!validate()) return
    setSubmitting(true)
    try {
      await login(email.trim(), password)
      navigate(returnTo.startsWith('/app') ? returnTo : '/app', { replace: true })
    } catch (err) {
      if (err instanceof ApiHttpError && err.status === 403) {
        setNeedsVerify(true)
      }
      setFormError((err as Error).message)
      setSubmitting(false)
    }
  }

  async function handleResend() {
    if (!email.trim()) return
    try {
      await resendVerification(email.trim())
      setResentNotice('Verification link sent. Check your inbox.')
    } catch (err) {
      setFormError((err as Error).message)
    }
  }

  return (
    <main className="auth-shell">
      <div className="auth-card card">
        <Link to="/app" className="wordmark auth-wordmark"><span>Brief</span><strong>Ready</strong></Link>
        <h1 className="auth-title">Log in</h1>

        {formError && (
          <div role="alert" className="message-banner error-banner">
            <div>{formError}</div>
            {needsVerify && (
              <button type="button" className="auth-inline-action" onClick={() => void handleResend()}>
                Resend verification email
              </button>
            )}
          </div>
        )}
        {resentNotice && <div role="status" className="message-banner success-banner">{resentNotice}</div>}

        <form onSubmit={handleSubmit} className="auth-form" noValidate>
          <div className="field">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              aria-invalid={!!fieldErrors.email}
            />
            {fieldErrors.email && <small className="field-error">{fieldErrors.email}</small>}
          </div>

          <div className="field">
            <div className="field-label-row">
              <label htmlFor="login-password">Password</label>
              <Link to="/forgot-password" className="auth-link-subtle">Forgot?</Link>
            </div>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              aria-invalid={!!fieldErrors.password}
            />
            {fieldErrors.password && <small className="field-error">{fieldErrors.password}</small>}
          </div>

          <button type="submit" className="primary-button auth-submit" disabled={submitting}>
            {submitting && <span className="button-spinner" />}
            {submitting ? 'Logging in…' : 'Log in'}
          </button>
        </form>

        <div className="auth-divider"><span>or</span></div>

        <button type="button" className="secondary-button auth-google" onClick={loginWithGoogle} disabled={submitting}>
          Continue with Google
        </button>

        <p className="auth-footer">
          Don&apos;t have an account? <Link to="/signup">Sign up</Link>
        </p>
      </div>
    </main>
  )
}
