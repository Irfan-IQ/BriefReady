import { Link } from 'react-router-dom'
import { useAuth } from '../../lib/auth'

export function SettingsPage() {
  const { state } = useAuth()

  return (
    <div className="content-wrap">
      <header className="dashboard-header">
        <div>
          <h1 className="page-title">Account settings</h1>
          <p className="page-sub">Profile and session details for your BriefReady account.</p>
        </div>
      </header>

      <section className="card">
        {state.kind === 'user' ? (
          <div className="settings-summary">
            <div>
              <strong>Email</strong>
              <p className="muted-note">{state.user.email}</p>
            </div>
            {state.user.display_name && (
              <div>
                <strong>Display name</strong>
                <p className="muted-note">{state.user.display_name}</p>
              </div>
            )}
            <p className="muted-note">Additional account preferences are coming soon.</p>
          </div>
        ) : (
          <div className="settings-summary">
            <p className="muted-note">You are currently browsing as a guest.</p>
            <div>
              <Link to="/login" className="primary-button auth-cta-link">Log in</Link>
            </div>
          </div>
        )}
      </section>
    </div>
  )
}
