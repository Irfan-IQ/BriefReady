import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { Dashboard } from './routes/Dashboard'
import { ProjectOverview } from './routes/ProjectOverview'
import { Conversation } from './routes/Conversation'
import { AnalysisWorkspace } from './routes/AnalysisWorkspace'
import { AppLayout } from './layout/AppLayout'

const HomePage = lazy(() => import('./routes/HomePage'))

function RouteFallback() {
  return <div className="route-fallback"><span className="button-spinner" /> Loading…</div>
}

function App() {
  return (
    <Suspense fallback={<RouteFallback />}>
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path="/app" element={<AppLayout />}>
          <Route index element={<Dashboard />} />
          <Route path="p/:projectId" element={<ProjectOverview />} />
          <Route path="p/:projectId/c/:chatId" element={<Conversation />} />
          <Route path="p/:projectId/c/:chatId/r/:runId" element={<Navigate to="review" replace />} />
          <Route path="p/:projectId/c/:chatId/r/:runId/:tab" element={<AnalysisWorkspace />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  )
}

export default App
