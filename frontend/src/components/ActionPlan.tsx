import { useEffect, useState } from 'react'
import { api } from '../lib/api'
import type { ActionTask, ClarificationQuestion } from '../types/api'
import type { ActionBriefResult } from '../types/engines'

interface Props { projectId: string; chatId: string; runId: string; tasks: ActionTask[]; questions: ClarificationQuestion[] }

export function ActionPlan({ projectId, chatId, runId, tasks, questions }: Props) {
  const [plan, setPlan] = useState<ActionBriefResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(tasks.length > 0)

  useEffect(() => {
    if (tasks.length === 0) return
    let active = true
    api.getActionBrief(projectId, chatId, runId)
      .then((result) => { if (active) setPlan(result) })
      .catch((reason: Error) => { if (active) setError(reason.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [projectId, chatId, runId, tasks.length])

  const taskById = new Map((plan?.tasks ?? tasks).map((task) => [task.id, task]))
  const questionById = new Map(questions.map((question) => [question.id, question.question]))
  const blockedById = new Map(plan?.blocked_tasks.map((item) => [item.task.id, item]) ?? [])
  const levels = plan?.dependency_levels ?? []
  const hasCycle = (plan?.cycle_task_ids.length ?? 0) > 0

  return <section className="delivery-panel" aria-label="Action plan">
    <div className="delivery-heading"><div><span className="section-kicker">FROM BRIEF TO BUILD</span><h4>Action plan</h4><p>Tasks are grouped by dependency level. Work in the same stage can move in parallel where blockers allow.</p></div><span className="question-count">{tasks.length} {tasks.length === 1 ? 'task' : 'tasks'}</span></div>
    {tasks.length === 0 ? <div className="delivery-empty"><strong>No action tasks in this analysis</strong><p>This is a valid result for requests that do not call for a delivery plan.</p></div> : <>
      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Building dependency view…</p>}
      {error && <p role="alert" className="message-banner error-banner">Could not load the dependency view: {error}. Saved tasks are shown below.</p>}
      {plan && (plan.validation_errors.length > 0 || hasCycle) && <div className="analysis-warning-card"><strong>Review task dependencies</strong><ul>{plan.validation_errors.map((item, index) => <li key={index}>{item}</li>)}{hasCycle && <li>A dependency cycle involves {plan.cycle_task_ids.length} {plan.cycle_task_ids.length === 1 ? 'task' : 'tasks'}; no ordered flow is shown.</li>}</ul></div>}
      {plan && !hasCycle && levels.length > 0 ? <div className="action-stages">{levels.map((taskIds, index) => <div className="action-stage" key={index}><div className="stage-heading"><span>STAGE {String(index + 1).padStart(2, '0')}</span><small>{taskIds.length > 1 ? 'Can run in parallel' : 'Next step'}</small></div><div className="stage-tasks">{taskIds.map((id) => {
        const task = taskById.get(id)
        if (!task) return null
        const blocked = blockedById.get(id)
        return <article key={id} className={`task-card ${blocked ? 'blocked' : ''}`}><div className="task-topline"><span>{task.category}</span><span>Priority {task.priority}</span></div><h5>{task.title}</h5><p>{task.description}</p>{task.depends_on.length > 0 && <div className="task-dependency"><strong>After</strong> {task.depends_on.map((dependencyId) => taskById.get(dependencyId)?.title ?? dependencyId).join(', ')}</div>}{blocked && <div className="task-blocker"><strong>Blocked</strong><span>{blocked.reason || 'A clarification or earlier task is still needed.'}</span>{blocked.blocking_clarification_ids.map((questionId) => <small key={questionId}>{questionById.get(questionId) ?? `Question ${questionId}`}</small>)}</div>}</article>
      })}</div></div>)}</div> : !loading && <div className="task-fallback">{(plan?.ordered_tasks.length ? plan.ordered_tasks : tasks).map((task) => <article key={task.id} className="task-card"><div className="task-topline"><span>{task.category}</span><span>Priority {task.priority}</span></div><h5>{task.title}</h5><p>{task.description}</p></article>)}</div>}
    </>}
  </section>
}
