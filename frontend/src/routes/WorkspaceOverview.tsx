import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowRight, BarChart3, CheckCircle2, Copy, FileText, HelpCircle, Info, Layers3, MessageCircle, MoreVertical, Scale, Send, Sparkles, Star, Wallet, Zap } from 'lucide-react'
import { FloatingMenu } from '../components/FloatingMenu'
import { BriefEditor } from '../components/BriefEditor'
import { Modal } from '../components/Modal'
import { RequirementReview } from '../components/RequirementReview'
import { QuestionsPanel } from '../components/QuestionsPanel'
import { useAnalysisLoading } from '../components/analysisLoadingContext'
import { technologyPresets } from '../lib/technologyPresets'
import { useApi, useProject, useRun } from '../lib/hooks'
import type { BriefVersion, ClarificationQuestion, RequirementStatus, TechnologyStackCandidate } from '../types/api'
import type { ActionBriefResult } from '../types/engines'

type ActionTab = 'plan' | 'stack'
type Priority = 'speed' | 'scale' | 'budget'
const criterionNames: Record<string, string> = {
  dev_speed: 'Fast Setup', deployment_simplicity: 'Easy Deployment', scalability: 'Scalable',
  cost_efficiency: 'Cost Efficient', maintainability: 'Maintainable', team_familiarity: 'Familiar',
}
const priorityItems: { key: Priority; label: string; icon: typeof Zap }[] = [
  { key: 'speed', label: 'Fastest to Build', icon: Zap },
  { key: 'scale', label: 'Scalable', icon: BarChart3 },
  { key: 'budget', label: 'Budget-Friendly', icon: Wallet },
]
const actionItems: { key: ActionTab; title: string; subtitle: string; icon: typeof FileText }[] = [
  { key: 'plan', title: 'Actionable Draft', subtitle: 'Turn requirements into an ordered execution plan.', icon: FileText },
  { key: 'stack', title: 'Suggested Technical Specifications', subtitle: 'Explore and compare recommended technologies.', icon: Layers3 },
]
const budgetWeights = technologyPresets.budget

function scoreCandidate(candidate: TechnologyStackCandidate, weights: typeof budgetWeights) {
  return Object.entries(weights).reduce((sum, [key, weight]) => sum + (candidate.criterion_scores[key] ?? 0) * weight, 0)
}

export function WorkspaceOverview() {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const { projectId: routeProjectId, chatId, runId } = useParams()
  const projectId = routeProjectId ?? 'standalone'
  const { data: project } = useProject(projectId)
  const { run, versions } = useRun(projectId, chatId, runId)
  useEffect(() => {
    if (!run.loading && (run.data || run.error) && projectId && chatId && runId) {
      analysisLoading.ready(projectId === 'standalone' ? `/app/c/${chatId}/r/${runId}` : `/app/p/${projectId}/c/${chatId}/r/${runId}`)
    }
  }, [run.loading, run.data, run.error, projectId, chatId, runId, analysisLoading])
  const [openPane, setOpenPane] = useState<ActionTab | null>(null)
  const [priority, setPriority] = useState<Priority>('speed')
  const [ranked, setRanked] = useState<TechnologyStackCandidate[] | null>(null)
  const [compareOpen, setCompareOpen] = useState(false)
  const [plan, setPlan] = useState<ActionBriefResult | null>(null)
  const [followUp, setFollowUp] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)
  const [reviewStatus, setReviewStatus] = useState<RequirementStatus | null>(null)
  const [questionsOpen, setQuestionsOpen] = useState(false)
  const firstVersion = versions.data?.[0]
  const briefResetKey = run.data ? `${run.data.id}:${firstVersion?.version ?? 0}` : ''
  const [briefState, setBriefState] = useState<{ key: string; draft: string; version: number | null }>({ key: '', draft: '', version: null })
  const [briefSaving, setBriefSaving] = useState(false)
  const [briefConflict, setBriefConflict] = useState(false)

  if (run.data && briefResetKey !== briefState.key) {
    setBriefState({ key: briefResetKey, draft: firstVersion?.content ?? run.data.response.brief_markdown, version: firstVersion?.version ?? null })
  }

  async function saveBrief() {
    if (!projectId || !chatId || !runId || !versions.data?.[0]) return
    setBriefSaving(true); setError(''); setNotice(''); setBriefConflict(false)
    try {
      const created = await api.saveBriefVersion(projectId, chatId, runId, briefState.draft, versions.data[0].version)
      versions.reload()
      setBriefState((state) => ({ ...state, version: created.version }))
      setNotice(`Saved brief version ${created.version}.`)
    } catch (reason) {
      const message = (reason as Error).message
      if (/409|stale|conflict|newer/i.test(message)) setBriefConflict(true)
      else setError(message)
      versions.reload()
    } finally { setBriefSaving(false) }
  }

  async function copyBrief() {
    setError('')
    try { await navigator.clipboard.writeText(briefState.draft); setNotice('Brief copied to clipboard.') }
    catch { setError('Clipboard unavailable. Select and copy the brief text manually.') }
  }

  function reloadBrief() {
    versions.reload()
    setBriefState({ key: '', draft: '', version: null })
    setBriefConflict(false)
  }

  function selectBriefVersion(version: BriefVersion) {
    setBriefState((state) => ({ ...state, draft: version.content, version: version.version }))
  }

  const response = run.data?.response
  const base = chatId && runId ? projectId === 'standalone' ? `/app/c/${chatId}/r/${runId}` : `/app/p/${projectId}/c/${chatId}/r/${runId}` : ''
  const confirmedCount = useMemo(() => response?.requirements.filter((item) => item.status === 'confirmed').length ?? 0, [response])
  const unclear = response?.requirements.filter((item) => item.status === 'unclear').length ?? 0
  const missing = response?.requirements.filter((item) => item.status === 'missing').length ?? 0
  const shownQuestions = response?.questions.slice(0, 3) ?? []
  const candidates = priority === 'budget'
    ? [...(response?.stack_candidates ?? [])].sort((a, b) => scoreCandidate(b, budgetWeights) - scoreCandidate(a, budgetWeights))
    : ranked ?? response?.stack_candidates ?? []
  const topCandidate = candidates[0]
  const tasks = plan?.ordered_tasks.length ? plan.ordered_tasks : response?.tasks ?? []
  const blocked = new Map(plan?.blocked_tasks.map((item) => [item.task.id, item.reason]) ?? [])

  useEffect(() => {
    if (openPane !== 'stack' || !response || !projectId || !chatId || !runId) return
    if (priority === 'budget') return
    let active = true
    api.rerankTechnology(projectId, chatId, runId, technologyPresets[priority])
      .then((result) => { if (active) setRanked(result.ranked_candidates) })
      .catch(() => { if (active) setRanked([...response.stack_candidates].sort((a, b) => scoreCandidate(b, technologyPresets[priority]) - scoreCandidate(a, technologyPresets[priority]))) })
    return () => { active = false }
  }, [api, openPane, priority, response, projectId, chatId, runId])

  useEffect(() => {
    if (openPane !== 'plan' || !projectId || !chatId || !runId) return
    let active = true
    api.getActionBrief(projectId, chatId, runId).then((result) => { if (active) setPlan(result) }).catch(() => {})
    return () => { active = false }
  }, [api, openPane, projectId, chatId, runId])

  async function copyText(value: string, success: string) {
    try { await navigator.clipboard.writeText(value); setNotice(success); setError('') }
    catch { setError('Clipboard unavailable. Select and copy the text manually.') }
  }

  async function copyQuestion(question: ClarificationQuestion) {
    await copyText(question.question, 'Question copied.')
  }

  async function submitFollowUp(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!response || !projectId || !chatId || !followUp.trim()) return
    setBusy(true); setError(''); analysisLoading.start()
    try {
      const result = await api.createAnalysis(projectId, chatId, { ...response.input, text: `${response.input.text.trim()}\n\nFollow-up: ${followUp.trim()}` })
      const path = projectId === 'standalone' ? `/app/c/${chatId}/r/${result.id}` : `/app/p/${projectId}/c/${chatId}/r/${result.id}`
      analysisLoading.complete(path)
      navigate(path)
      setFollowUp('')
    } catch (reason) { setError((reason as Error).message); analysisLoading.fail() }
    finally { setBusy(false) }
  }

  if (!projectId || !chatId || !runId) return null
  if (run.loading) return <div className="br-workspace-loading" role="status">Loading analysis…</div>
  if (run.error) return <div className="br-workspace-loading" role="alert">{run.error}</div>
  if (!run.data || !response) return null

  return <div className="br-workspace">
    <section className="br-analysis-panel" aria-label="Requirement analysis">
      <header className="br-analysis-header">
        <MessageCircle size={25} className="br-purple" />
        <h1>{project?.name ?? response.chat_title ?? 'Chat'} – Requirement Analysis</h1>
        <time dateTime={run.data.created_at}>{new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }).format(new Date(run.data.created_at))}</time>
        <div className="br-menu-wrap"><button type="button" className="br-plain-icon" aria-label="Analysis menu" aria-expanded={menuOpen} onClick={(event) => { setMenuAnchor(event.currentTarget); setMenuOpen((value) => !value) }}><MoreVertical size={19} /></button>{menuOpen && menuAnchor && <FloatingMenu anchor={menuAnchor} onClose={() => setMenuOpen(false)} className="br-menu"><Link onClick={() => setMenuOpen(false)} to={`${base}/review`}>Detailed view</Link><Link onClick={() => setMenuOpen(false)} to={`${base}/brief`}>Edit brief</Link><Link onClick={() => setMenuOpen(false)} to={`${base}/changes`}>Changes</Link></FloatingMenu>}</div>
      </header>
      {response.analysis_status === 'degraded' && <div className="br-warning" role="status"><AlertTriangle size={16} /> Analysis needs review. Some findings may be unavailable.</div>}

      <section className="br-brief-section" aria-label="Overall Brief">
        <header className="br-brief-header">
          <Sparkles size={20} />
          <div><h2>Overall Brief</h2><p>Comprehensive project brief with full version history.</p></div>
        </header>
        <div className="br-brief-body">
          <BriefEditor
            content={briefState.draft}
            versions={versions.data ?? []}
            selectedVersion={briefState.version}
            saving={briefSaving}
            conflict={briefConflict}
            onChange={(value) => setBriefState((state) => ({ ...state, draft: value }))}
            onSave={() => void saveBrief()}
            onSelectVersion={selectBriefVersion}
            onCopy={() => void copyBrief()}
            onReload={reloadBrief}
            onDismissConflict={() => setBriefConflict(false)}
          />
        </div>
      </section>

      <div className="br-classification" aria-label="Requirement classifications">
        <button type="button" className="br-status-card confirmed" aria-haspopup="dialog" onClick={() => setReviewStatus('confirmed')}>
          <CheckCircle2 size={22} fill="currentColor" />
          <span><strong>Confirmed ({confirmedCount})</strong><small>Clearly specified requirements · tap to review evidence</small></span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
        <button type="button" className="br-status-card unclear" aria-haspopup="dialog" onClick={() => setReviewStatus('unclear')}>
          <HelpCircle size={22} fill="currentColor" />
          <span><strong>Vague ({unclear})</strong><small>Details that need clarification · tap to review</small></span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
        <button type="button" className="br-status-card missing" aria-haspopup="dialog" onClick={() => setReviewStatus('missing')}>
          <AlertTriangle size={22} />
          <span><strong>Missing ({missing})</strong><small>Information not provided · tap to review</small></span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
      </div>

      <section className="br-info-card br-questions-card">
        <div className="br-questions-head">
          <h2><MessageCircle size={20} />Suggested Questions <span className="br-count-chip">{response.questions.length}</span></h2>
          <button type="button" className="br-expand-link" aria-haspopup="dialog" onClick={() => setQuestionsOpen(true)}>Expand Questions <ArrowRight size={14} aria-hidden /></button>
        </div>
        {shownQuestions.length ? <div className="br-question-list">{shownQuestions.map((item) => <div className="br-question-row" key={item.id}><span>{item.question}</span><button type="button" aria-label={`Copy question: ${item.question}`} title="Copy question" onClick={() => void copyQuestion(item)}><Copy size={16} /></button><button type="button" aria-label={`Open all questions`} title="Open full question panel" onClick={() => setQuestionsOpen(true)}><Send size={16} /></button></div>)}</div> : <p className="br-empty">No clarification questions for this request.</p>}
        {response.questions.length > 3 && <button type="button" className="br-see-all br-see-all-btn" onClick={() => setQuestionsOpen(true)}>View All Questions <ArrowRight size={14} /></button>}
      </section>

      <form className="br-composer" onSubmit={(event) => void submitFollowUp(event)}><input aria-label="Follow-up details" placeholder="Ask a follow-up or add more details..." value={followUp} onChange={(event) => setFollowUp(event.target.value)} /><button type="submit" aria-label="Analyze follow-up" className="br-send" disabled={busy || !followUp.trim()}><ArrowRight size={19} /></button></form>
      {notice && <p className="br-inline-notice" role="status">{notice}</p>}{error && <p className="br-inline-error" role="alert">{error}</p>}
    </section>

    <aside className="br-action-panel br-action-panel-compact" aria-label="Action Center">
      <div className="br-action-heading"><Zap size={20} fill="currentColor" /><div><h2>Action Center</h2><p>Turn analysis into actionable output.</p></div></div>
      <div className="br-action-choices">
        {actionItems.map((item) => (
          <button type="button" key={item.key} className="br-action-choice" aria-haspopup="dialog" onClick={() => setOpenPane(item.key)}>
            <span className="br-action-icon"><item.icon size={22} /></span>
            <span><strong>{item.title}</strong><small>{item.subtitle}</small></span>
            <ArrowRight size={16} aria-hidden />
          </button>
        ))}
      </div>
    </aside>

    <Modal
      open={reviewStatus !== null}
      onClose={() => setReviewStatus(null)}
      size="wide"
      title={reviewStatus === 'confirmed' ? 'Confirmed requirements' : reviewStatus === 'unclear' ? 'Vague requirements' : reviewStatus === 'missing' ? 'Missing requirements' : 'Requirements'}
      subtitle={reviewStatus === 'missing' ? 'These details were not provided by the client.' : 'Each finding links to the exact source quotation that supports it.'}
    >
      {reviewStatus && <RequirementReview analysis={response} initialStatus={reviewStatus} />}
    </Modal>

    <Modal
      open={questionsOpen}
      onClose={() => setQuestionsOpen(false)}
      size="wide"
      title="Suggested clarification questions"
      subtitle="Adjust priorities, re-rank, and draft clarification messages."
    >
      <QuestionsPanel projectId={projectId} chatId={chatId} runId={runId} questions={response.questions} />
    </Modal>

    <Modal
      open={openPane === 'plan'}
      onClose={() => setOpenPane(null)}
      size="wide"
      title={<span><FileText size={18} aria-hidden /> Actionable Draft</span>}
      subtitle="A step-by-step execution plan based on this analysis."
    >
      <div className="br-overlay-plan">
        {tasks.length ? <>
          <ol className="br-task-list">{tasks.map((task) => <li key={task.id}><div><strong>{task.title}</strong><span>{task.category}</span></div><p>{task.description}</p>{blocked.has(task.id) && <small>Blocked: {blocked.get(task.id)}</small>}</li>)}</ol>
          <div className="br-overlay-actions">
            <button type="button" className="br-compare" onClick={() => void copyText(tasks.map((task, index) => `${index + 1}. ${task.title}\n${task.description}`).join('\n\n'), 'Draft copied.')}><Copy size={16} />Copy draft</button>
            <Link className="br-action-detail-link" to={`${base}/plan`}>Open detailed plan <ArrowRight size={14} /></Link>
          </div>
        </> : <p className="br-empty">No action tasks were generated for this request.</p>}
      </div>
    </Modal>

    <Modal
      open={openPane === 'stack'}
      onClose={() => setOpenPane(null)}
      size="wide"
      title={<span><Sparkles size={18} aria-hidden /> Suggested Technical Specifications</span>}
      subtitle="Recommended technology stacks based on your priorities."
    >
      <div className="br-overlay-stack">
        {response.input.project_type !== 'software' ? <p className="br-empty">Technology stacks apply to software projects. This request is marked as {response.input.project_type}.</p> : candidates.length === 0 ? <p className="br-empty">No stack candidates yet. Add more technical detail to compare options.</p> : <>
          <div className="br-priority-row"><strong>Priority:</strong>{priorityItems.map((item) => <button type="button" key={item.key} className={priority === item.key ? 'active' : ''} aria-pressed={priority === item.key} onClick={() => { setRanked(null); setPriority(item.key) }}><item.icon size={14} />{item.label}</button>)}</div>
          {topCandidate && <div className="br-stack-card"><div className="br-stack-head"><div className="br-stack-icon"><Layers3 size={24} /></div><div><strong>{topCandidate.name}</strong><small>{topCandidate.components.map((component) => component.name).join(' · ')}</small></div><span className="br-recommended"><Star size={12} /> Recommended</span></div><p>{topCandidate.rationale}</p><div className="br-stack-tags">{Object.entries(topCandidate.criterion_scores).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([key]) => <span key={key}><Zap size={12} />{criterionNames[key] ?? key}</span>)}</div></div>}
          {candidates.length > 1 && <><button type="button" className="br-compare" aria-expanded={compareOpen} onClick={() => setCompareOpen((value) => !value)}><Scale size={17} />{compareOpen ? 'Hide Other Options' : 'Compare Other Options'}</button>{compareOpen && <div className="br-compare-list">{candidates.slice(1).map((item) => <div key={item.id}><strong>{item.name}</strong><small>{item.components.map((component) => component.name).join(' · ')}</small><p>{item.rationale}</p></div>)}</div>}</>}
          <p className="br-overlay-footnote"><Info size={13} aria-hidden /> Open the detailed view for adjustable weights and full comparison.</p>
          <Link className="br-action-detail-link" to={`${base}/stack`}>Open detailed stack view <ArrowRight size={14} /></Link>
        </>}
      </div>
    </Modal>
  </div>
}
