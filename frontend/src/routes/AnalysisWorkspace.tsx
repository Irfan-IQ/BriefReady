import { useMemo, useState } from 'react'
import { Link, NavLink, useParams } from 'react-router-dom'
import { api } from '../lib/api'
import { useProject, useRun } from '../lib/hooks'
import type { BriefVersion } from '../types/api'
import { RequirementReview } from '../components/RequirementReview'
import { BriefEditor } from '../components/BriefEditor'
import { QuestionsPanel } from '../components/QuestionsPanel'
import { ActionPlan } from '../components/ActionPlan'
import { StackPanel } from '../components/StackPanel'

type TabKey = 'review' | 'brief' | 'questions' | 'plan' | 'stack' | 'changes'

export function AnalysisWorkspace() {
  const { projectId, chatId, runId, tab } = useParams()
  const activeTab = (tab ?? 'review') as TabKey
  const { data: project } = useProject(projectId)
  const { run, versions } = useRun(projectId, chatId, runId)
  const firstVersion = versions.data?.[0]
  const resetKey = run.data ? `${run.data.id}:${firstVersion?.version ?? 0}` : ''
  const [draftState, setDraftState] = useState<{ key: string; draft: string; version: number | null }>({ key: '', draft: '', version: null })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  if (run.data && resetKey !== draftState.key) {
    setDraftState({ key: resetKey, draft: firstVersion?.content ?? run.data.response.brief_markdown, version: firstVersion?.version ?? null })
  }

  const draft = draftState.draft
  const selectedVersion = draftState.version
  const setDraft = (value: string) => setDraftState((state) => ({ ...state, draft: value }))

  async function saveBrief() {
    if (!projectId || !chatId || !runId || !versions.data?.[0]) return
    setSaving(true); setError(''); setNotice('')
    try {
      const created = await api.saveBriefVersion(projectId, chatId, runId, draft, versions.data[0].version)
      versions.reload()
      setDraftState((state) => ({ ...state, version: created.version }))
      setNotice(`Saved brief version ${created.version}.`)
    } catch (reason) { setError((reason as Error).message); versions.reload() }
    finally { setSaving(false) }
  }

  async function copyBrief() {
    setError('')
    try { await navigator.clipboard.writeText(draft); setNotice('Brief copied to clipboard.') }
    catch { setError('Clipboard unavailable. Select and copy the brief text manually.') }
  }

  const summary = useMemo(() => {
    const response = run.data?.response
    if (!response) return null
    const requirements = response.requirements
    return {
      total: requirements.length,
      confirmed: requirements.filter((item) => item.status === 'confirmed').length,
      unclear: requirements.filter((item) => item.status === 'unclear').length,
      missing: requirements.filter((item) => item.status === 'missing').length,
      questions: response.questions.length,
      blocking: response.questions.filter((q) => q.blocking).length,
      tasks: response.tasks.length,
      stack: response.stack_candidates.length,
    }
  }, [run.data])

  if (!projectId || !chatId || !runId) return null

  const tabs: { key: TabKey; label: string; count?: number; show?: boolean }[] = [
    { key: 'review', label: '01 Review', count: summary?.total },
    { key: 'brief', label: '02 Brief', count: versions.data?.length ?? 0 },
    { key: 'questions', label: '03 Questions', count: summary?.questions },
    { key: 'plan', label: '04 Plan', count: summary?.tasks },
    { key: 'stack', label: '05 Stack', count: summary?.stack, show: run.data?.response.input.project_type === 'software' },
    { key: 'changes', label: '06 Changes' },
  ]

  function onSelectVersion(version: BriefVersion) {
    setDraftState((state) => ({ ...state, draft: version.content, version: version.version }))
  }

  return (
    <div className="content-wrap">
      <div className="breadcrumb">
        <Link to={`/app/p/${projectId}`}>{project?.name ?? 'Project'}</Link>
        <span>/</span>
        <Link to={`/app/p/${projectId}/c/${chatId}`}>Conversation</Link>
      </div>

      {run.loading && <p role="status" className="loading-card"><span className="button-spinner" /> Loading analysis…</p>}
      {run.error && <div role="alert" className="message-banner error-banner">{run.error}</div>}

      {run.data && (
        <>
          <header className="workspace-summary">
            <h2>Analysis</h2>
            {summary && (
              <ul className="summary-chips" aria-label="Analysis summary">
                <li><strong>{summary.total}</strong> requirements</li>
                <li><span className="status-dot status-dot-confirmed" />{summary.confirmed} Confirmed</li>
                <li><span className="status-dot status-dot-unclear" />{summary.unclear} Unclear</li>
                <li><span className="status-dot status-dot-missing" />{summary.missing} Missing</li>
                <li>{summary.questions} questions ({summary.blocking} blocking)</li>
                <li>{summary.tasks} tasks</li>
              </ul>
            )}
            <span className={`result-status ${run.data.response.analysis_status === 'degraded' ? 'degraded' : ''}`}>
              {run.data.response.analysis_status === 'degraded' ? 'Needs review' : 'Complete'}
            </span>
          </header>

          <nav className="workspace-tabs" role="tablist" aria-label="Analysis sections">
            {tabs.filter((item) => item.show !== false).map((item) => (
              <NavLink
                key={item.key}
                to={`/app/p/${projectId}/c/${chatId}/r/${runId}/${item.key}`}
                role="tab"
                aria-selected={activeTab === item.key}
                className={({ isActive }) => `workspace-tab ${isActive ? 'active' : ''}`}
              >
                {item.label}
                {typeof item.count === 'number' && <span className="tab-count">{item.count}</span>}
              </NavLink>
            ))}
          </nav>

          {error && <div role="alert" className="message-banner error-banner">{error}</div>}
          {notice && <div role="status" className="message-banner success-banner">{notice}</div>}

          <div className="workspace-tab-panel">
            {activeTab === 'review' && <RequirementReview analysis={run.data.response} />}
            {activeTab === 'brief' && (
              <BriefEditor
                content={draft}
                versions={versions.data ?? []}
                selectedVersion={selectedVersion}
                saving={saving}
                onChange={setDraft}
                onSave={saveBrief}
                onSelectVersion={onSelectVersion}
                onCopy={copyBrief}
              />
            )}
            {activeTab === 'questions' && (
              <QuestionsPanel projectId={projectId} chatId={chatId} runId={runId} questions={run.data.response.questions} />
            )}
            {activeTab === 'plan' && (
              <ActionPlan projectId={projectId} chatId={chatId} runId={runId} tasks={run.data.response.tasks} questions={run.data.response.questions} />
            )}
            {activeTab === 'stack' && (
              <StackPanel projectId={projectId} chatId={chatId} runId={runId} candidates={run.data.response.stack_candidates} />
            )}
            {activeTab === 'changes' && (
              <div className="empty-card"><h3>Change tracking</h3><p>Version compare and run compare are coming in phase 6.</p></div>
            )}
          </div>
        </>
      )}
    </div>
  )
}
