import { lazy, Suspense, useEffect } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { Dashboard } from './routes/Dashboard'
import { ProjectOverview } from './routes/ProjectOverview'
import { Conversation } from './routes/Conversation'
import { AnalysisWorkspace } from './routes/AnalysisWorkspace'
import { WorkspaceOverview } from './routes/WorkspaceOverview'
import { LoginPage } from './routes/auth/LoginPage'
import { SignupPage } from './routes/auth/SignupPage'
import { VerifyEmailPage } from './routes/auth/VerifyEmailPage'
import { ForgotPasswordPage } from './routes/auth/ForgotPasswordPage'
import { ResetPasswordPage } from './routes/auth/ResetPasswordPage'
import { SettingsPage } from './routes/auth/SettingsPage'
import { AppLayout } from './layout/AppLayout'
import { useGuestMigration } from './lib/auth'
import { remapPathnameWithMigration } from './lib/guestStore'

const HomePage = lazy(() => import('./routes/HomePage'))

function RouteFallback() {
  return <div className="route-fallback"><span className="button-spinner" /> Loading…</div>
}

function GuestMigrationRouteSync() {
  const { lastMigrationMap } = useGuestMigration()
  const location = useLocation()
  const navigate = useNavigate()

  useEffect(() => {
    if (!lastMigrationMap) return
    const nextPath = remapPathnameWithMigration(location.pathname, lastMigrationMap)
    if (nextPath !== location.pathname) {
      navigate(`${nextPath}${location.search}`, { replace: true })
    }
  }, [lastMigrationMap, location.pathname, location.search, navigate])

  return null
}

function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <GuestMigrationRouteSync />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/verify" element={<VerifyEmailPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/app" element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="p/:projectId" element={<ProjectOverview />} />
          <Route path="p/:projectId/c/:chatId" element={<Conversation />} />
          <Route path="p/:projectId/c/:chatId/r/:runId" element={<WorkspaceOverview />} />
          <Route path="p/:projectId/c/:chatId/r/:runId/:tab" element={<AnalysisWorkspace />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}

export default App
