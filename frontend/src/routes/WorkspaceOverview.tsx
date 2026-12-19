import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, ArrowRight, CheckCircle2, ClipboardList, Clock3, Copy, FileText, HelpCircle, History, Layers3, MessageCircle, MoreVertical, Send, Sparkles, Zap } from 'lucide-react'
import { FloatingMenu } from '../components/FloatingMenu'
import { BriefEditor } from '../components/BriefEditor'
import { MustHaveFeatures } from '../components/MustHaveFeatures'
import { Modal } from '../components/Modal'
import { RequirementReview } from '../components/RequirementReview'
import { requirementStatusCopy } from '../components/requirementStatusCopy'
import { QuestionsPanel } from '../components/QuestionsPanel'
import { ClarificationFormBuilder } from '../components/ClarificationFormBuilder'
import { ClarificationFormManager } from '../components/ClarificationFormManager'
import { ClarificationFormReadyModal } from '../components/ClarificationFormReadyModal'
import { ActionPlan } from '../components/ActionPlan'
import { StackPanel } from '../components/StackPanel'
import { ChangesTab } from '../components/ChangesTab'
import { useAnalysisLoading } from '../components/analysisLoadingContext'
import { useAuth } from '../lib/auth'
import { clarificationFormApi } from '../lib/clarificationFormApi'
import { useApi, useProject, useRun, useRuns } from '../lib/hooks'
import type { ClarificationQuestion, RequirementStatus } from '../types/api'
import type { ClarificationFormSource, PublishResponse } from '../types/clarificationForm'

type ActionTab = 'plan' | 'stack'
const actionItems: { key: ActionTab; title: string; subtitle: string; icon: typeof FileText }[] = [
  { key: 'plan', title: 'Actionable Draft', subtitle: 'Turn requirements into an ordered execution plan.', icon: FileText },
  { key: 'stack', title: 'Suggested Technical Specifications', subtitle: 'Explore and compare recommended technologies.', icon: Layers3 },
]

export function WorkspaceOverview() {
  const api = useApi()
  const navigate = useNavigate()
  const analysisLoading = useAnalysisLoading()
  const { projectId: routeProjectId, chatId, runId } = useParams()
  const projectId = routeProjectId ?? 'standalone'
  const { data: project } = useProject(projectId)
  const { data: runSummaries } = useRuns(projectId, chatId)
  const { run, versions } = useRun(projectId, chatId, runId)
  useEffect(() => {
    if (!run.loading && (run.data || run.error) && projectId && chatId && runId) {
      analysisLoading.ready(projectId === 'standalone' ? `/app/c/${chatId}/r/${runId}` : `/app/p/${projectId}/c/${chatId}/r/${runId}`)
    }
  }, [run.loading, run.data, run.error, projectId, chatId, runId, analysisLoading])
  const [openPane, setOpenPane] = useState<ActionTab | null>(null)
  const [followUp, setFollowUp] = useState('')
  const [followUpOpen, setFollowUpOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const { state: authState } = useAuth()
  const [formBuilderOpen, setFormBuilderOpen] = useState(false)
  const [formBuilderQuestions, setFormBuilderQuestions] = useState<ClarificationQuestion[]>([])
  const [editingFormId, setEditingFormId] = useState<string | null>(null)
  const [formManagementOpen, setFormManagementOpen] = useState(false)
  const [projectFormsCount, setProjectFormsCount] = useState<number>(0)
  const [formNotice, setFormNotice] = useState('')
  const [formError, setFormError] = useState('')
  const [generatingForm, setGeneratingForm] = useState(false)
  const [readyForm, setReadyForm] = useState<PublishResponse | null>(null)
  const isGuestOrUnauthenticated = authState.kind !== 'user'
  const isStandalone = projectId === 'standalone'
  const canCreateForm = !isGuestOrUnauthenticated && (!isStandalone || Boolean(chatId))
  const formSource: ClarificationFormSource = useMemo(
    () => (isStandalone ? { kind: 'chat', chatId: chatId ?? '' } : { kind: 'project', projectId }),
    [isStandalone, chatId, projectId],
  )
  const formSourceLabel = isStandalone ? 'Standalone chat' : (project?.name ?? 'Project')

  useEffect(() => {
    if (!canCreateForm) return
    let cancelled = false
    clarificationFormApi.listFormsForSource(formSource).then((forms) => {
      if (!cancelled) setProjectFormsCount(forms.length)
    }).catch(() => {
      // Non-fatal: keep count at 0
    })
    return () => { cancelled = true }
  }, [canCreateForm, formSource])

  async function handleGenerateAndPublishForm(selectedQuestions: ClarificationQuestion[]) {
    setFormNotice('')
    setFormError('')
    if (isGuestOrUnauthenticated) {
      setFormNotice('Sign in to create and share client clarification forms.')
      return
    }
    if (!chatId || !runId) {
      setFormError('Unable to determine the current analysis run.')
      return
    }
    if (selectedQuestions.length === 0) {
      setFormNotice('BriefReady couldn\'t find any eligible clarification questions in this analysis. Try running a more detailed analysis or add questions manually.')
      return
    }
    setGeneratingForm(true)
    try {
      const defaultTitle = isStandalone
        ? 'Client Clarification Form'
        : `${project?.name ?? 'Project'} — Client Clarification`
      const published = await clarificationFormApi.generateAndPublishFormForSource(formSource, {
        source_type: 'analysis_run',
        analysis_run_id: runId,
        question_ids: selectedQuestions.map((q) => q.id),
        max_questions: 20,
        title: defaultTitle,
      })
      setQuestionsOpen(false)
      setProjectFormsCount((c) => c + 1)
      setReadyForm(published)
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to generate clarification form.')
    } finally {
      setGeneratingForm(false)
    }
  }

  function handleLaunchFormBuilder(selectedQuestions: ClarificationQuestion[]) {
    setFormNotice('')
    if (isGuestOrUnauthenticated) {
      setFormNotice('Sign in to create and manage client clarification forms.')
      return
    }
    if (isStandalone && !chatId) {
      setFormNotice('Unable to determine the current chat for this clarification form.')
      return
    }
    setQuestionsOpen(false)
    setEditingFormId(null)
    setFormBuilderQuestions(selectedQuestions)
    setFormBuilderOpen(true)
  }

  function handleOpenFormManagement() {
    setFormNotice('')
    if (isGuestOrUnauthenticated) {
      setFormNotice('Sign in to manage client clarification forms and responses.')
      return
    }
    if (isStandalone && !chatId) {
      setFormNotice('Unable to determine the current chat for this clarification form.')
      return
    }
    if (projectFormsCount === 0) {
      setFormNotice('Please create a clarification form first to manage it and view responses.')
      return
    }
    setFormManagementOpen(true)
  }

  const [error, setError] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [reviewStatus, setReviewStatus] = useState<RequirementStatus | 'all'>('all')
  const openReview = (status: RequirementStatus | 'all') => { setReviewStatus(status); setReviewOpen(true) }
  const [questionsOpen, setQuestionsOpen] = useState(false)
  const [focusedQuestionId, setFocusedQuestionId] = useState<string | null>(null)
  const [changesOpen, setChangesOpen] = useState(false)
  const openQuestions = (questionId: string | null = null) => { setFocusedQuestionId(questionId); setQuestionsOpen(true) }
  const closeQuestions = () => { setQuestionsOpen(false); setFocusedQuestionId(null) }
  const openClarificationFromPlan = (questionId: string) => { setOpenPane(null); setFocusedQuestionId(questionId); setQuestionsOpen(true) }
  const firstVersion = versions.data?.[0]
  const briefResetKey = run.data ? `${run.data.id}:${firstVersion?.version ?? 0}` : ''
  const [briefState, setBriefState] = useState<{ key: string; draft: string }>({ key: '', draft: '' })
  const [briefSaving, setBriefSaving] = useState(false)
  const [briefConflict, setBriefConflict] = useState(false)

  if (run.data && briefResetKey !== briefState.key) {
    setBriefState({ key: briefResetKey, draft: firstVersion?.content ?? run.data.response.brief_markdown })
  }

  async function saveBrief() {
    if (!projectId || !chatId || !runId || !versions.data?.[0]) return
    setBriefSaving(true); setError(''); setNotice(''); setBriefConflict(false)
    try {
      await api.saveBriefVersion(projectId, chatId, runId, briefState.draft, versions.data[0].version)
      versions.reload()
      setNotice('Brief saved successfully.')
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
    setBriefState({ key: '', draft: '' })
    setBriefConflict(false)
  }

  const response = run.data?.response
  const analysisDate = run.data?.created_at ? new Date(run.data.created_at) : null
  const hasValidAnalysisDate = !!analysisDate && Number.isFinite(analysisDate.getTime())
  const savedBriefContent = firstVersion?.content ?? response?.brief_markdown ?? ''
  const confirmedRequirements = useMemo(
    () => response?.requirements.filter((item) => item.status === 'confirmed') ?? [],
    [response],
  )
  const confirmedCount = confirmedRequirements.length
  const unclear = response?.requirements.filter((item) => item.status === 'unclear').length ?? 0
  const missing = response?.requirements.filter((item) => item.status === 'missing').length ?? 0
  const shownQuestions = response?.questions.slice(0, 3) ?? []
  const draftToCopy = response?.tasks.map((task, index) => [
    `${index + 1}. ${task.title}`, task.description, task.explanation,
    ...task.blocking_clarification_ids.map(id => response.questions.find(question => question.id === id)?.question),
  ].filter(Boolean).join('\n')).join('\n\n')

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
      const result = await api.createAnalysis(projectId, chatId, { ...response.input, text: `${response.input.text.trim()}\n\nFollow-up: ${followUp.trim()}` }, analysisLoading.stage)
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
        {hasValidAnalysisDate ? <time dateTime={run.data.created_at}><Clock3 size={14} aria-hidden />Analysed on {new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' }).format(analysisDate)}</time> : <span className="br-analysis-date">Analysis date unavailable</span>}
        <div className="br-menu-wrap"><button type="button" className="br-plain-icon" aria-label="Analysis menu" aria-expanded={menuOpen} onClick={(event) => { setMenuAnchor(event.currentTarget); setMenuOpen((value) => !value) }}><MoreVertical size={19} /></button>{menuOpen && menuAnchor && <FloatingMenu anchor={menuAnchor} onClose={() => setMenuOpen(false)} className="br-menu"><button type="button" role="menuitem" onClick={() => { setMenuOpen(false); setChangesOpen(true) }}>Changes</button></FloatingMenu>}</div>
      </header>
      <section className="br-brief-section" aria-label="Overall Brief">
        <header className="br-brief-header">
          <Sparkles size={20} />
          <div><h2>Overall Brief</h2><p>Your structured, actionable project brief. {briefState.draft !== savedBriefContent ? 'Unsaved user edits are not independently verified.' : firstVersion?.origin === 'user_authored' || (firstVersion?.version ?? 1) > 1 ? 'Saved user edits are not independently verified.' : 'Generated from the checked analysis.'}</p></div>
        </header>
        <div className="br-brief-body">
          <BriefEditor
            content={briefState.draft}
            savedContent={savedBriefContent}
            saving={briefSaving}
            conflict={briefConflict}
            canSave={Boolean(versions.data?.[0])}
            onChange={(value) => setBriefState((state) => ({ ...state, draft: value }))}
            onSave={() => void saveBrief()}
            onCopy={() => void copyBrief()}
            onReload={reloadBrief}
            onDismissConflict={() => setBriefConflict(false)}
            checklist={(
              <MustHaveFeatures
                requirements={confirmedRequirements}
                runId={runId}
                projectId={projectId}
                chatId={chatId}
              />
            )}
          />
        </div>
      </section>

      <div className="br-classification" aria-label="Requirement classifications">
        <button type="button" className="br-status-card confirmed" aria-haspopup="dialog" onClick={() => openReview('confirmed')}>
          <CheckCircle2 size={22} fill="currentColor" />
          <span className="br-status-main">
            <strong>Confirmed <span className="br-status-count">({confirmedCount})</span></strong>
            <small>Requirements explicitly supported by the original client request.</small>
            <span className="br-status-action">View requirements <ArrowRight size={12} aria-hidden /></span>
          </span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
        <button type="button" className="br-status-card unclear" aria-haspopup="dialog" onClick={() => openReview('unclear')}>
          <HelpCircle size={22} fill="currentColor" />
          <span className="br-status-main">
            <strong>Vague <span className="br-status-count">({unclear})</span></strong>
            <small>Requirements mentioned by the client that need further clarification.</small>
            <span className="br-status-action">View requirements <ArrowRight size={12} aria-hidden /></span>
          </span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
        <button type="button" className="br-status-card missing" aria-haspopup="dialog" onClick={() => openReview('missing')}>
          <AlertTriangle size={22} />
          <span className="br-status-main">
            <strong>Missing <span className="br-status-count">({missing})</span></strong>
            <small>Important project details that have not been provided by the client.</small>
            <span className="br-status-action">View requirements <ArrowRight size={12} aria-hidden /></span>
          </span>
          <ArrowRight size={14} aria-hidden className="br-status-arrow" />
        </button>
      </div>

      <section className="br-info-card br-questions-card">
        <div className="br-questions-head">
          <h2 id="suggested-questions"><MessageCircle size={20} />Suggested Questions <span className="br-count-chip">{response.questions.length}</span></h2>
          <button type="button" className="br-expand-link" aria-haspopup="dialog" onClick={() => openQuestions(null)}>Expand Questions <ArrowRight size={14} aria-hidden /></button>
        </div>
        {shownQuestions.length ? <div className="br-question-list">{shownQuestions.map((item) => <div className="br-question-row" key={item.id}><span>{item.question}</span><button type="button" aria-label={`Copy question: ${item.question}`} title="Copy question" onClick={() => void copyQuestion(item)}><Copy size={16} /></button><button type="button" aria-label="Open all questions" title="Open full question panel" onClick={() => openQuestions(item.id)}><Send size={16} /></button></div>)}</div> : <p className="br-empty">No clarification questions for this request.</p>}
        {response.questions.length > 3 && <button type="button" className="br-see-all br-see-all-btn" onClick={() => openQuestions(null)}>View All Questions <ArrowRight size={14} /></button>}
        <div className="br-clarification-form-card">
          <div className="br-clarification-form-card-head">
            <span className="br-clarification-form-icon" aria-hidden><ClipboardList size={20} /></span>
            <div className="br-clarification-form-copy">
              <span className="br-clarification-form-eyebrow">Client Questionnaire</span>
              <strong>Client Clarification Form</strong>
              <p>Turn unresolved questions into a polished, shareable form your client can answer without signing in.</p>
            </div>
            {response.questions.length > 0 && (
              <span className="br-clarification-form-count">
                {response.questions.length} question{response.questions.length === 1 ? '' : 's'}
              </span>
            )}
          </div>
          <div className="br-clarification-form-actions">
            <button
              type="button"
              className={`primary-button br-clarification-form-primary${generatingForm ? ' is-loading' : ''}`}
              onClick={() => void handleGenerateAndPublishForm(response.questions)}
              disabled={response.questions.length === 0 || generatingForm}
            >
              {generatingForm ? (
                <><span className="button-spinner" aria-hidden /> Preparing your form…</>
              ) : (
                <><Sparkles size={15} aria-hidden /> Generate Client Form</>
              )}
            </button>
            <button
              type="button"
              className="secondary-button br-clarification-form-secondary"
              onClick={() => handleLaunchFormBuilder(response.questions)}
              disabled={generatingForm}
            >
              Customize Before Sharing
            </button>
            <button
              type="button"
              className="br-clarification-form-link"
              onClick={handleOpenFormManagement}
            >
              Manage Forms &amp; Responses{canCreateForm && projectFormsCount > 0 ? ` (${projectFormsCount})` : ''}
            </button>
          </div>
          {response.questions.length === 0 && (
            <p className="br-inline-notice">
              BriefReady couldn&apos;t find any eligible clarification questions in this analysis. Try running a more detailed analysis or add questions manually.
            </p>
          )}
          {formError && (
            <p className="br-inline-error br-clarification-form-error" role="alert">
              <AlertTriangle size={14} aria-hidden />
              <span>{formError}</span>
            </p>
          )}
          {formNotice && <p className="br-inline-notice" role="status">{formNotice}</p>}
        </div>
      </section>

      {followUpOpen ? <form className="br-composer" onSubmit={(event) => void submitFollowUp(event)}><input aria-label="Follow-up details" placeholder="Ask a follow-up or add more details..." value={followUp} onChange={(event) => setFollowUp(event.target.value)} /><button type="submit" aria-label="Analyze follow-up" className="br-send" disabled={busy || !followUp.trim()}><ArrowRight size={19} /></button></form> : <button type="button" className="br-continue-conversation" onClick={() => setFollowUpOpen(true)}>Continue conversation <ArrowRight size={15} /></button>}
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
      open={reviewOpen}
      onClose={() => setReviewOpen(false)}
      size="wide"
      title={requirementStatusCopy[reviewStatus].title}
      subtitle={requirementStatusCopy[reviewStatus].subtitle}
    >
      {reviewOpen && <RequirementReview analysis={response} status={reviewStatus} onStatusChange={setReviewStatus} />}
    </Modal>

    <Modal
      open={questionsOpen}
      onClose={closeQuestions}
      size="wide"
      title="Suggested clarification questions"
      subtitle="Adjust priorities, re-rank, and draft clarification messages."
    >
      <QuestionsPanel
        projectId={projectId}
        chatId={chatId}
        runId={runId}
        questions={response.questions}
        focusQuestionId={focusedQuestionId}
        onCreateForm={handleLaunchFormBuilder}
        onGenerateForm={(qs) => void handleGenerateAndPublishForm(qs)}
        generatingForm={generatingForm}
      />
    </Modal>

    <ClarificationFormReadyModal
      open={readyForm !== null}
      onClose={() => setReadyForm(null)}
      published={readyForm}
      sourceLabel={formSourceLabel}
      onCustomize={() => handleLaunchFormBuilder(response.questions)}
      onManageResponses={() => setFormManagementOpen(true)}
    />

    <ClarificationFormBuilder
      open={formBuilderOpen}
      onClose={() => {
        setFormBuilderOpen(false)
        setEditingFormId(null)
      }}
      source={formSource}
      sourceLabel={formSourceLabel}
      runId={runId}
      initialQuestions={formBuilderQuestions}
      existingFormId={editingFormId}
      onPublished={() => setProjectFormsCount((c) => c + 1)}
      onOpenManagement={() => setFormManagementOpen(true)}
    />

    <ClarificationFormManager
      open={formManagementOpen}
      onClose={() => setFormManagementOpen(false)}
      source={formSource}
      chatId={chatId}
      onEditDraft={(fid) => {
        setEditingFormId(fid)
        setFormBuilderQuestions([])
        setFormBuilderOpen(true)
      }}
      onApplied={() => {
        setNotice('Clarification answers applied to project.')
      }}
    />

    <Modal
      open={openPane === 'plan'}
      onClose={() => setOpenPane(null)}
      size="wide"
      title={<span><FileText size={18} aria-hidden /> Actionable Draft</span>}
      subtitle={`Turn requirements into an ordered execution plan.${response.tasks.length ? ` · ${response.tasks.length} task${response.tasks.length === 1 ? '' : 's'}` : ''}`}
    >
      <div className="br-overlay-plan">
        <ActionPlan
          projectId={projectId}
          chatId={chatId}
          runId={runId}
          tasks={response.tasks}
          questions={response.questions}
          onOpenClarification={openClarificationFromPlan}
        />
        {draftToCopy && (
          <div className="br-overlay-actions">
            <button type="button" className="br-compare" onClick={() => void copyText(draftToCopy, 'Draft copied.')}><Copy size={16} />Copy draft</button>
          </div>
        )}
      </div>
    </Modal>

    <Modal
      open={openPane === 'stack'}
      onClose={() => setOpenPane(null)}
      size="wide"
      title={<span><Sparkles size={18} aria-hidden /> Suggested Technical Specifications</span>}
      subtitle={`Explore and compare recommended technologies.${response.stack_candidates.length ? ` · ${response.stack_candidates.length} candidate${response.stack_candidates.length === 1 ? '' : 's'}` : ''}`}
    >
      <div className="br-overlay-stack">
        {response.input.project_type !== 'software' ? (
          <p className="br-empty">Technology stacks apply to software projects. This request is marked as {response.input.project_type}.</p>
        ) : (
          <StackPanel
            projectId={projectId}
            chatId={chatId}
            runId={runId}
            candidates={response.stack_candidates}
          />
        )}
      </div>
    </Modal>

    <Modal
      open={changesOpen}
      onClose={() => setChangesOpen(false)}
      size="wide"
      title={<span><History size={18} aria-hidden /> Requirement Changes</span>}
      subtitle="Compare requirement changes across runs and review analysis activity."
    >
      {changesOpen && (
        <ChangesTab
          projectId={projectId}
          chatId={chatId}
          runId={runId}
          currentRun={run.data}
          runSummaries={runSummaries ?? []}
        />
      )}
    </Modal>
  </div>
}
