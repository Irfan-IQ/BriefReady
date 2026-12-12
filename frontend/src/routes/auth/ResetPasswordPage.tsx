import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../lib/auth'

export function ResetPasswordPage() {
  const { confirmPasswordReset } = useAuth()
  const [searchParams] = useSearchParams()
  const token = searchParams.get('token')?.trim() ?? ''
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ password?: string; confirm?: string }>({})
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [done, setDone] = useState(false)

  function validate(): boolean {
    const next: { password?: string; confirm?: string } = {}
    if (!newPassword) next.password = 'New password is required.'
    else if (newPassword.length < 8) next.password = 'Password must be at least 8 characters.'
    if (!confirmPassword) next.confirm = 'Please confirm your new password.'
    else if (confirmPassword !== newPassword) next.confirm = 'Passwords do not match.'
    setFieldErrors(next)
    return Object.keys(next).length === 0
  }

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFormError('')
    if (!token) {
      setFormError('Missing password reset token.')
      return
    }
    if (!validate()) return
    setSubmitting(true)
    try {
      await confirmPasswordReset(token, newPassword)
      setDone(true)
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
        <h1 className="auth-title">Choose a new password</h1>

        {formError && <div role="alert" className="message-banner error-banner">{formError}</div>}

        {done ? (
          <div className="auth-status-block">
            <div role="status" className="message-banner success-banner">
              Your password has been updated. Sign in with your new password.
            </div>
            <Link to="/login" className="primary-button auth-submit auth-cta-link">Log in</Link>
          </div>
        ) : (
          <>
            <form onSubmit={handleSubmit} className="auth-form" noValidate>
              <div className="field">
                <label htmlFor="reset-password">New password</label>
                <input
                  id="reset-password"
                  type="password"
                  autoComplete="new-password"
                  value={newPassword}
                  onChange={(event) => setNewPassword(event.target.value)}
                  aria-invalid={!!fieldErrors.password}
                />
                {fieldErrors.password && <small className="field-error">{fieldErrors.password}</small>}
              </div>

              <div className="field">
                <label htmlFor="reset-confirm">Confirm password</label>
                <input
                  id="reset-confirm"
                  type="password"
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(event) => setConfirmPassword(event.target.value)}
                  aria-invalid={!!fieldErrors.confirm}
                />
                {fieldErrors.confirm && <small className="field-error">{fieldErrors.confirm}</small>}
              </div>

              <button type="submit" className="primary-button auth-submit" disabled={submitting}>
                {submitting && <span className="button-spinner" />}
                {submitting ? 'Updating password…' : 'Update password'}
              </button>
            </form>

            <p className="auth-footer">
              <Link to="/login">Back to login</Link>
            </p>
          </>
        )}
      </div>
    </main>
  )
}
