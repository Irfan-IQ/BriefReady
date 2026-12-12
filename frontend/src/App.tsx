import { Navigate, Route, Routes } from 'react-router-dom'
import { HomePage } from './routes/HomePage'
import { Dashboard } from './routes/Dashboard'
import { ProjectOverview } from './routes/ProjectOverview'
import { Conversation } from './routes/Conversation'
import { AnalysisWorkspace } from './routes/AnalysisWorkspace'
import { AppLayout } from './layout/AppLayout'

function App() {
  return (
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
  )
}

export default App
