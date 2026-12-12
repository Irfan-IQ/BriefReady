import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, GitBranch, List, HelpCircle } from 'lucide-react'
import { useApi } from '../lib/hooks'
import type { ActionTask, ActionTaskCategory, ClarificationQuestion } from '../types/api'
import type { ActionBriefResult } from '../types/engines'

const PlanGraph = lazy(() => import('./PlanGraph'))

interface Props {
  projectId: string
  chatId: string
  runId: string
  tasks: ActionTask[]
  questions: ClarificationQuestion[]
}

const categoryColors: Record<ActionTaskCategory, string> = {
  discovery: 'category-discovery',
  design: 'category-design',
  build: 'category-build',
  integration: 'category-integration',
  testing: 'category-testing',
  launch: 'category-launch',
  other: 'category-other',
}

export function ActionPlan({ projectId, chatId, runId, tasks, questions }: Props) {
  const api = useApi()
  const navigate = useNavigate()
  const { projectId: urlProject, chatId: urlChat, runId: urlRun } = useParams()
  const [plan, setPlan] = useState<ActionBriefResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(tasks.length > 0)
  const [view, setView] = useState<'graph' | 'list'>('graph')
  const [activeId, setActiveId] = useState<string | null>(null)

  useEffect(() => {
    if (tasks.length === 0) return
    let active = true
    api.getActionBrief(projectId, chatId, runId)
      .then((result) => { if (active) { setPlan(result); setLoading(false) } })
      .catch((reason: Error) => { if (active) { setError(reason.message); setLoading(false) } })
    return () => { active = false }
  }, [api, projectId, chatId, runId, tasks.length])

  const questionMap = useMemo(() => new Map(questions.map((item) => [item.id, item])), [questions])
  const taskMap = useMemo(() => new Map((plan?.tasks ?? tasks).map((task) => [task.id, task])), [plan, tasks])
  const blockedById = useMemo(
    () => new Map(plan?.blocked_tasks.map((item) => [item.task.id, item]) ?? []),
    [plan],
  )
  const levels = plan?.dependency_levels ?? []
  const edges = plan?.edges ?? []
  const hasCycle = (plan?.cycle_task_ids.length ?? 0) > 0

  if (tasks.length === 0) {
    return (
      <section className="delivery-panel" aria-label="Action plan">
        <div className="delivery-empty">
          <strong>No tasks for this request.</strong>
          <p>That's valid — not every request needs a delivery plan.</p>
        </div>
      </section>
    )
  }

  function goToQuestion(questionId: string) {
    const target = `/app/p/${urlProject ?? projectId}/c/${urlChat ?? chatId}/r/${urlRun ?? runId}/questions`
    navigate(target, { state: { focusQuestionId: questionId } })
  }

  return (
    <section className="delivery-panel" aria-label="Action plan">
      <div className="plan-controls">
        <div className="segmented" role="radiogroup" aria-label="Plan view">
          <button type="button" role="radio" aria-checked={view === 'graph'} className={view === 'graph' ? 'active' : ''} onClick={() => setView('graph')}>
            <GitBranch size={13} /> Graph
          </button>
          <button type="button" role="radio" aria-checked={view === 'list'} className={view === 'list' ? 'active' : ''} onClick={() => setView('list')}>
            <List size={13} /> List
          </button>
        </div>
        <span className="muted-note">{tasks.length} tasks · {levels.length} stages · {blockedById.size} blocked</span>
      </div>

      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Building dependency view…</p>}
      {error && <p role="alert" className="message-banner error-banner">Could not load the dependency view: {error}. Saved tasks are shown below.</p>}

      {plan && (plan.validation_errors.length > 0 || hasCycle) && (
        <div className="analysis-warning-card">
          <div>
            <AlertTriangle size={14} className="warning-icon" aria-hidden />
            <div>
              <strong>Review task dependencies</strong>
              <p>{hasCycle ? 'A dependency cycle was detected; the graph view falls back to list order.' : 'The planner reported validation issues.'}</p>
            </div>
          </div>
          <ul>
            {plan.validation_errors.map((item, index) => <li key={index}>{item}</li>)}
            {hasCycle && <li>Cycle touches {plan.cycle_task_ids.length} {plan.cycle_task_ids.length === 1 ? 'task' : 'tasks'}.</li>}
          </ul>
        </div>
      )}

      {view === 'graph' && plan && !hasCycle && levels.length > 0 ? (
        <Suspense fallback={<div className="plan-graph-fallback"><span className="button-spinner" /> Loading graph…</div>}>
          <PlanGraph tasks={plan.tasks} levels={levels} edges={edges} blockedById={blockedById} activeId={activeId} onSelect={setActiveId} />
        </Suspense>
      ) : null}

      {(view === 'list' || !plan || hasCycle || levels.length === 0) && (
        <div className="plan-list">
          {(plan?.ordered_tasks.length ? plan.ordered_tasks : tasks).map((task) => {
            const blocked = blockedById.get(task.id)
            return (
              <article
                key={task.id}
                className={`task-card-v2 ${blocked ? 'blocked' : ''} ${activeId === task.id ? 'active' : ''}`}
                onClick={() => setActiveId(task.id === activeId ? null : task.id)}
                tabIndex={0}
              >
                <header>
                  <span className={`category-chip ${categoryColors[task.category]}`}>{task.category}</span>
                  <span className="priority-chip">P{task.priority}</span>
                </header>
                <h5>{task.title}</h5>
                <p>{task.description}</p>
                {task.depends_on.length > 0 && (
                  <div className="task-depends">
                    <strong>After:</strong>
                    {task.depends_on.map((id) => (
                      <span key={id} className="dep-chip">{taskMap.get(id)?.title ?? id}</span>
                    ))}
                  </div>
                )}
                {task.requirement_ids.length > 0 && (
                  <div className="task-requirements">
                    <strong>Requirements:</strong>
                    {task.requirement_ids.slice(0, 3).map((id) => <span key={id} className="req-chip">{id.slice(0, 8)}</span>)}
                    {task.requirement_ids.length > 3 && <span className="req-chip">+{task.requirement_ids.length - 3}</span>}
                  </div>
                )}
                {blocked && (
                  <aside className="task-blocker-callout">
                    <AlertTriangle size={13} aria-hidden />
                    <div>
                      <strong>Blocked{blocked.blocking_clarification_ids.length > 0 ? ' by question' : ''}</strong>
                      <p>{blocked.reason || 'A clarification or earlier task is needed first.'}</p>
                      {blocked.blocking_clarification_ids.map((id) => {
                        const question = questionMap.get(id)
                        return (
                          <button
                            key={id}
                            type="button"
                            className="blocked-question-link"
                            onClick={(event) => { event.stopPropagation(); goToQuestion(id) }}
                          >
                            <HelpCircle size={12} /> {question?.question ?? `Question ${id}`}
                          </button>
                        )
                      })}
                    </div>
                  </aside>
                )}
              </article>
            )
          })}
        </div>
      )}
    </section>
  )
}
