import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowRight, BarChart3, Check, CheckCircle2, ClipboardList, Copy, FileText, HelpCircle, Info, Layers3, Mail, MessageCircle, MoreVertical, Scale, Send, Sparkles, Star, Wallet, Zap } from 'lucide-react'
import { GmailPanel } from '../components/GmailPanel'
import { FloatingMenu } from '../components/FloatingMenu'
import { useAnalysisLoading } from '../components/analysisLoadingContext'
import { technologyPresets } from '../lib/technologyPresets'
import { useApi, useProject, useRun } from '../lib/hooks'
import type { ClarificationQuestion, TechnologyStackCandidate } from '../types/api'
import type { ActionBriefResult } from '../types/engines'

type ActionTab = 'plan' | 'stack' | 'gmail'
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
  { key: 'plan', title: 'Actionable Draft', subtitle: 'A step-by-step plan to build it', icon: FileText },
  { key: 'stack', title: 'Tech Stack', subtitle: 'Get the best technology recommendations', icon: Layers3 },
  { key: 'gmail', title: 'Gmail', subtitle: 'Import and analyse project requests from email', icon: Mail },
]
const budgetWeights = technologyPresets.budget

function scoreCandidate(candidate: TechnologyStackCandidate, weights: typeof budgetWeights) {
  return Object.entries(weights).reduce((sum, [key, weight]) => sum + (candidate.criterion_scores[key] ?? 0) * weight, 0)
}

function selectedQuestionsMessage(questions: ClarificationQuestion[]) {
  if (!questions.length) return ''
  return ['Hi,', '', 'Could you help clarify the following points?', '', ...questions.map((item, index) => `${index + 1}. ${item.question}`), '', 'Thanks.'].join('\n')
}

export function WorkspaceOverview() {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const { projectId: routeProjectId, chatId, runId } = useParams()
  const projectId = routeProjectId ?? 'standalone'
  const { data: project } = useProject(projectId)
  const { run } = useRun(projectId, chatId, runId)
  useEffect(() => {
    if (!run.loading && (run.data || run.error) && projectId && chatId && runId) {
      analysisLoading.ready(projectId === 'standalone' ? `/app/c/${chatId}/r/${runId}` : `/app/p/${projectId}/c/${chatId}/r/${runId}`)
    }
  }, [run.loading, run.data, run.error, projectId, chatId, runId, analysisLoading])
  const [tab, setTab] = useState<ActionTab | null>(null)
  const [priority, setPriority] = useState<Priority>('speed')
  const [ranked, setRanked] = useState<TechnologyStackCandidate[] | null>(null)
  const [compareOpen, setCompareOpen] = useState(false)
  const [plan, setPlan] = useState<ActionBriefResult | null>(null)
  const [questionIds, setQuestionIds] = useState<string[]>([])
  const [clientMessage, setClientMessage] = useState('')
  const [followUp, setFollowUp] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)

  const response = run.data?.response
  const base = chatId && runId ? projectId === 'standalone' ? `/app/c/${chatId}/r/${runId}` : `/app/p/${projectId}/c/${chatId}/r/${runId}` : ''
  const confirmed = useMemo(() => response?.requirements.filter((item) => item.status === 'confirmed') ?? [], [response])
  const unclear = response?.requirements.filter((item) => item.status === 'unclear').length ?? 0
  const missing = response?.requirements.filter((item) => item.status === 'missing').length ?? 0
  const features = confirmed.filter((item) => ['feature', 'deliverable', 'deadline', 'constraint'].includes(item.category))
  const shownQuestions = response?.questions.slice(0, 3) ?? []
  const selectedQuestions = response?.questions.filter((item) => questionIds.includes(item.id)) ?? []
  const summary = response?.input.text.trim().slice(0, 340) || 'No request text available.'
  const candidates = priority === 'budget'
    ? [...(response?.stack_candidates ?? [])].sort((a, b) => scoreCandidate(b, budgetWeights) - scoreCandidate(a, budgetWeights))
    : ranked ?? response?.stack_candidates ?? []
  const topCandidate = candidates[0]
  const tasks = plan?.ordered_tasks.length ? plan.ordered_tasks : response?.tasks ?? []
  const blocked = new Map(plan?.blocked_tasks.map((item) => [item.task.id, item.reason]) ?? [])

  useEffect(() => {
    if (tab !== 'stack' || !response || !projectId || !chatId || !runId) return
    if (priority === 'budget') return
    let active = true
    api.rerankTechnology(projectId, chatId, runId, technologyPresets[priority])
      .then((result) => { if (active) setRanked(result.ranked_candidates) })
      .catch(() => { if (active) setRanked([...response.stack_candidates].sort((a, b) => scoreCandidate(b, technologyPresets[priority]) - scoreCandidate(a, technologyPresets[priority]))) })
    return () => { active = false }
  }, [api, tab, priority, response, projectId, chatId, runId])

  useEffect(() => {
    if (tab !== 'plan' || !projectId || !chatId || !runId) return
    let active = true
    api.getActionBrief(projectId, chatId, runId).then((result) => { if (active) setPlan(result) }).catch(() => {})
    return () => { active = false }
  }, [api, tab, projectId, chatId, runId])

  async function copyText(value: string, success: string) {
    try { await navigator.clipboard.writeText(value); setNotice(success); setError('') }
    catch { setError('Clipboard unavailable. Select and copy the text manually.') }
  }

  function sendQuestion(question: ClarificationQuestion) {
    const ids = questionIds.includes(question.id) ? questionIds : [...questionIds, question.id]
    setQuestionIds(ids)
    setClientMessage(selectedQuestionsMessage(response?.questions.filter((item) => ids.includes(item.id)) ?? []))
    setTab('gmail')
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
      <div className="br-overall"><Sparkles size={22} /><div><h2>Overall Brief</h2><p>{summary}</p></div></div>
      <div className="br-status-grid">
        <Link to={`${base}/review`} className="br-status-card confirmed"><CheckCircle2 size={22} fill="currentColor" /><span><strong>Confirmed ({confirmed.length})</strong><small>Clearly specified requirements</small></span></Link>
        <Link to={`${base}/review`} className="br-status-card unclear"><HelpCircle size={22} fill="currentColor" /><span><strong>Not Sure ({unclear})</strong><small>Details that need clarification</small></span></Link>
        <Link to={`${base}/review`} className="br-status-card missing"><AlertTriangle size={22} /><span><strong>Vague ({missing})</strong><small>Broad or unclear requirements</small></span></Link>
      </div>
      <div className="br-detail-grid">
        <section className="br-info-card"><h2><ClipboardList size={20} />Must-Have Features</h2>{features.length ? <ul className="br-feature-list">{features.map((item) => <li key={item.id}><span><Check size={12} /></span>{item.statement}</li>)}</ul> : <p className="br-empty">No confirmed features yet. Review the request to resolve open details.</p>}</section>
        <section className="br-info-card"><h2><MessageCircle size={20} />Suggested Questions</h2>{shownQuestions.length ? <div className="br-question-list">{shownQuestions.map((item) => <div className="br-question-row" key={item.id}><span>{item.question}</span><button type="button" aria-label={`Copy question: ${item.question}`} title="Copy question" onClick={() => void copyText(item.question, 'Question copied.')}><Copy size={16} /></button><button type="button" aria-label={`Add question to client message: ${item.question}`} title="Add to client message" onClick={() => sendQuestion(item)}><Send size={16} /></button></div>)}</div> : <p className="br-empty">No clarification questions for this request.</p>}{(response.questions.length > 3) && <Link className="br-see-all" to={`${base}/questions`}>See all questions <ArrowRight size={14} /></Link>}</section>
      </div>
      <form className="br-composer" onSubmit={(event) => void submitFollowUp(event)}><input aria-label="Follow-up details" placeholder="Ask a follow-up or add more details..." value={followUp} onChange={(event) => setFollowUp(event.target.value)} /><button type="submit" aria-label="Analyze follow-up" className="br-send" disabled={busy || !followUp.trim()}><ArrowRight size={19} /></button></form>
      {notice && <p className="br-inline-notice" role="status">{notice}</p>}{error && <p className="br-inline-error" role="alert">{error}</p>}
    </section>
    <aside className="br-action-panel" aria-label="Action Center">
      <div className="br-action-heading"><Zap size={26} fill="currentColor" /><div><h2>Action Center</h2><p>Turn analysis into actionable output.</p></div></div>
      {tab === null ? <div className="br-action-choices">{actionItems.map((item) => <button type="button" key={item.key} className="br-action-choice" onClick={() => setTab(item.key)}><span className="br-action-icon"><item.icon size={30} /></span><span><strong>{item.title}</strong><small>{item.subtitle}</small></span><ArrowRight size={18} /></button>)}</div> :
        <><div className="br-segmented" role="tablist" aria-label="Action Center views">{actionItems.map((item) => <button key={item.key} type="button" role="tab" aria-selected={tab === item.key} className={tab === item.key ? 'active' : ''} onClick={() => setTab(tab === item.key ? null : item.key)}><item.icon size={15} />{item.title}</button>)}</div>
          {tab === 'stack' && <div className="br-action-content"><h3><Sparkles size={18} />Tech Stack Advisor <Info size={15} className="br-muted-icon" /></h3><p className="br-subcopy">Recommended technology stacks based on your priorities.</p>
            {response.input.project_type !== 'software' ? <p className="br-empty">Technology stacks apply to software projects. This request is marked as {response.input.project_type}.</p> : candidates.length === 0 ? <p className="br-empty">No stack candidates yet. Add more technical detail to compare options.</p> : <>
              <div className="br-priority-row"><strong>Priority:</strong>{priorityItems.map((item) => <button type="button" key={item.key} className={priority === item.key ? 'active' : ''} aria-pressed={priority === item.key} onClick={() => { setRanked(null); setPriority(item.key) }}><item.icon size={14} />{item.label}</button>)}</div>
              {topCandidate && <div className="br-stack-card"><div className="br-stack-head"><div className="br-stack-icon"><Layers3 size={24} /></div><div><strong>{topCandidate.name}</strong><small>{topCandidate.components.map((component) => component.name).join(' · ')}</small></div><span className="br-recommended"><Star size={12} /> Recommended</span></div><p>{topCandidate.rationale}</p><div className="br-stack-tags">{Object.entries(topCandidate.criterion_scores).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([key]) => <span key={key}><Zap size={12} />{criterionNames[key] ?? key}</span>)}</div></div>}
              {candidates.length > 1 && <><button type="button" className="br-compare" aria-expanded={compareOpen} onClick={() => setCompareOpen((value) => !value)}><Scale size={17} />{compareOpen ? 'Hide Other Options' : 'Compare Other Options'}</button>{compareOpen && <div className="br-compare-list">{candidates.slice(1).map((item) => <div key={item.id}><strong>{item.name}</strong><small>{item.components.map((component) => component.name).join(' · ')}</small><p>{item.rationale}</p></div>)}</div>}</>}
            </>}</div>}
          {tab === 'plan' && <div className="br-action-content"><h3><FileText size={18} />Actionable Draft</h3><p className="br-subcopy">A step-by-step plan based on this analysis.</p>{tasks.length ? <><ol className="br-task-list">{tasks.map((task) => <li key={task.id}><div><strong>{task.title}</strong><span>{task.category}</span></div><p>{task.description}</p>{blocked.has(task.id) && <small>Blocked: {blocked.get(task.id)}</small>}</li>)}</ol><button type="button" className="br-compare" onClick={() => void copyText(tasks.map((task, index) => `${index + 1}. ${task.title}\n${task.description}`).join('\n\n'), 'Draft copied.')}><Copy size={16} />Copy draft</button></> : <p className="br-empty">No action tasks were generated for this request.</p>}<Link className="br-action-detail-link" to={`${base}/plan`}>Open detailed plan <ArrowRight size={14} /></Link></div>}
          {tab === 'gmail' && <div className="br-action-content"><h3><Mail size={18} />Client Message</h3><p className="br-subcopy">Copy this message to ask for clarification. BriefReady does not send email.</p><textarea aria-label="Client clarification message" value={clientMessage} onChange={(event) => setClientMessage(event.target.value)} placeholder="Use the send icon beside a suggested question to add it here." />{selectedQuestions.length > 0 && <small className="br-selected-count">{selectedQuestions.length} question{selectedQuestions.length === 1 ? '' : 's'} selected</small>}<button type="button" className="br-compare" disabled={!clientMessage.trim()} onClick={() => void copyText(clientMessage, 'Message copied.')}><Copy size={16} />Copy message</button>{projectId !== 'standalone' && <GmailPanel projectId={projectId} chatId={chatId} runId={runId} projectType={response.input.project_type} onImported={async (importedRunId, importedChatId) => { navigate(`/app/p/${projectId}/c/${importedChatId}/r/${importedRunId}`) }} />}</div>}
        </>}
    </aside>
  </div>
}
