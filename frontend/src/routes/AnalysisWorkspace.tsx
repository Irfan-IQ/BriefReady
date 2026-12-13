import { useMemo, useState } from 'react'
import { Link, NavLink, useNavigate, useParams } from 'react-router-dom'
import { BookOpen, ChevronDown, AlertTriangle } from 'lucide-react'
import { useApi, useProject, useRun, useRuns } from '../lib/hooks'
import type { BriefVersion } from '../types/api'
import { RequirementReview } from '../components/RequirementReview'
import { BriefEditor } from '../components/BriefEditor'
import { QuestionsPanel } from '../components/QuestionsPanel'
import { ActionPlan } from '../components/ActionPlan'
import { StackPanel } from '../components/StackPanel'
import { KnowledgeDrawer } from '../components/KnowledgeDrawer'
import { ChangesTab } from '../components/ChangesTab'

type TabKey = 'review' | 'brief' | 'questions' | 'plan' | 'stack' | 'changes'

export function AnalysisWorkspace() {
  const api = useApi()
  const { projectId: routeProjectId, chatId, runId, tab } = useParams()
  const projectId = routeProjectId ?? 'standalone'
  const chatBase = projectId === 'standalone' ? `/app/c/${chatId}` : `/app/p/${projectId}/c/${chatId}`
  const navigate = useNavigate()
  const activeTab = (tab ?? 'review') as TabKey
  const { data: project } = useProject(projectId)
  const { data: runSummaries } = useRuns(projectId, chatId)
  const { run, versions } = useRun(projectId, chatId, runId)
  const firstVersion = versions.data?.[0]
  const resetKey = run.data ? `${run.data.id}:${firstVersion?.version ?? 0}` : ''
  const [draftState, setDraftState] = useState<{ key: string; draft: string; version: number | null }>({ key: '', draft: '', version: null })
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [conflict, setConflict] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [degradedDismissed, setDegradedDismissed] = useState(false)

  if (run.data && resetKey !== draftState.key) {
    setDraftState({ key: resetKey, draft: firstVersion?.content ?? run.data.response.brief_markdown, version: firstVersion?.version ?? null })
  }

  const draft = draftState.draft
  const selectedVersion = draftState.version
  const setDraft = (value: string) => setDraftState((state) => ({ ...state, draft: value }))

  async function saveBrief() {
    if (!projectId || !chatId || !runId || !versions.data?.[0]) return
    setSaving(true); setError(''); setNotice(''); setConflict(false)
    try {
      const created = await api.saveBriefVersion(projectId, chatId, runId, draft, versions.data[0].version)
      versions.reload()
      setDraftState((state) => ({ ...state, version: created.version }))
      setNotice(`Saved brief version ${created.version}.`)
    } catch (reason) {
      const message = (reason as Error).message
      if (/409|stale|conflict|newer/i.test(message)) setConflict(true)
      else setError(message)
      versions.reload()
    } finally { setSaving(false) }
  }

  async function copyBrief() {
    setError('')
    try { await navigator.clipboard.writeText(draft); setNotice('Brief copied to clipboard.') }
    catch { setError('Clipboard unavailable. Select and copy the brief text manually.') }
  }

  function reloadBrief() {
    versions.reload()
    setDraftState({ key: '', draft: '', version: null })
    setConflict(false)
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
      blocking: response.questions.filter((item) => item.blocking).length,
      tasks: response.tasks.length,
      stack: response.stack_candidates.length,
    }
  }, [run.data])

  const analysisWarnings = useMemo(() => {
    if (!run.data) return [] as string[]
    const unique = new Set<string>()
    for (const warning of run.data.response.warnings) if (warning) unique.add(warning)
    for (const item of run.data.response.extractor_results) for (const warning of item.warnings) if (warning) unique.add(warning)
    return Array.from(unique)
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

  function goToTab(next: TabKey) {
    navigate(`${chatBase}/r/${runId}/${next}`)
  }

  function onSelectVersion(version: BriefVersion) {
    setDraftState((state) => ({ ...state, draft: version.content, version: version.version }))
  }

  return (
    <div className="content-wrap workspace-wrap">
      <div className="workspace-topbar">
        <div className="breadcrumb">
          {project && <><Link to={`/app/p/${projectId}`}>{project.name}</Link><span>/</span></>}
          <Link to={chatBase}>{project ? 'Conversation' : run.data?.response.chat_title ?? 'Chat'}</Link>
        </div>
        <div className="workspace-topbar-right">
          {runSummaries && runSummaries.length > 0 && (
            <label className="run-selector">
              <ChevronDown size={14} aria-hidden />
              <span className="sr-only">Analysis</span>
              <select
                value={runId}
                onChange={(event) => navigate(`${chatBase}/r/${event.target.value}/${activeTab}`)}
              >
                {runSummaries.map((item) => (
                  <option key={item.id} value={item.id}>
                    {new Date(item.created_at).toLocaleDateString()} · {item.input_preview}
                  </option>
                ))}
              </select>
            </label>
          )}
          {run.data && (
            <span className={`result-status ${run.data.response.analysis_status === 'degraded' ? 'degraded' : ''}`}>
              {run.data.response.analysis_status === 'degraded' ? 'Needs review' : 'Complete'}
            </span>
          )}
          {project && <button type="button" className="secondary-button" onClick={() => setDrawerOpen(true)}><BookOpen size={13} /> Project knowledge</button>}
        </div>
      </div>

      {run.loading && <p role="status" className="loading-card"><span className="button-spinner" /> Loading analysis…</p>}
      {run.error && <div role="alert" className="message-banner error-banner">{run.error}</div>}

      {run.data && (
        <>
          {(run.data.response.analysis_status === 'degraded' || analysisWarnings.length > 0) && (
            <details open={!degradedDismissed} className="degraded-warning">
              <summary onClick={(event) => { event.preventDefault(); setDegradedDismissed((value) => !value) }}>
                <AlertTriangle size={14} aria-hidden />
                <strong>Review before using this analysis</strong>
                <span>{run.data.response.analysis_status === 'degraded' ? 'Some pipeline steps were incomplete.' : `${analysisWarnings.length} warning${analysisWarnings.length === 1 ? '' : 's'}.`}</span>
              </summary>
              {analysisWarnings.length > 0 && (
                <ul>{analysisWarnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
              )}
            </details>
          )}

          {summary && (
            <nav className="summary-chips" aria-label="Analysis summary">
              <button type="button" onClick={() => goToTab('review')}><strong>{summary.total}</strong> requirements</button>
              <button type="button" onClick={() => goToTab('review')}><span className="status-dot status-dot-confirmed" />{summary.confirmed} Confirmed</button>
              <button type="button" onClick={() => goToTab('review')}><span className="status-dot status-dot-unclear" />{summary.unclear} Unclear</button>
              <button type="button" onClick={() => goToTab('review')}><span className="status-dot status-dot-missing" />{summary.missing} Missing</button>
              <button type="button" onClick={() => goToTab('questions')}>{summary.questions} questions{summary.blocking > 0 && <em> ({summary.blocking} blocking)</em>}</button>
              <button type="button" onClick={() => goToTab('plan')}>{summary.tasks} tasks</button>
            </nav>
          )}

          <nav className="workspace-tabs" role="tablist" aria-label="Analysis sections">
            {tabs.filter((item) => item.show !== false).map((item, index, array) => (
              <NavLink
                key={item.key}
                to={`${chatBase}/r/${runId}/${item.key}`}
                role="tab"
                aria-selected={activeTab === item.key}
                tabIndex={activeTab === item.key ? 0 : -1}
                onKeyDown={(event) => {
                  if (event.key === 'ArrowRight' || event.key === 'ArrowLeft') {
                    event.preventDefault()
                    const direction = event.key === 'ArrowRight' ? 1 : -1
                    const next = array[(index + direction + array.length) % array.length]
                    goToTab(next.key)
                  }
                }}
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
                conflict={conflict}
                onChange={setDraft}
                onSave={saveBrief}
                onSelectVersion={onSelectVersion}
                onCopy={copyBrief}
                onReload={reloadBrief}
                onDismissConflict={() => setConflict(false)}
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
              <ChangesTab
                projectId={projectId}
                chatId={chatId}
                runId={runId}
                currentRun={run.data}
                runSummaries={runSummaries ?? []}
                versions={versions.data ?? []}
              />
            )}
          </div>
        </>
      )}

      {project && <KnowledgeDrawer projectId={projectId} open={drawerOpen} onClose={() => setDrawerOpen(false)} />}
    </div>
  )
}
