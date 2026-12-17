import { useCallback, useEffect, useMemo, useState } from 'react'
import { AlertTriangle, HelpCircle, ChevronDown, X } from 'lucide-react'
import { useApi } from '../lib/hooks'
import type { ActionTask, ClarificationQuestion } from '../types/api'
import type { ActionBriefResult, BlockedTask } from '../types/engines'

interface Props {
  projectId: string
  chatId: string
  runId: string
  tasks: ActionTask[]
  questions: ClarificationQuestion[]
  onOpenClarification?: (questionId: string) => void
}

type TaskStatus = 'ready' | 'blocked' | 'waiting'

const statusLabel: Record<TaskStatus, string> = {
  ready: 'Ready',
  blocked: 'Awaiting clarification',
  waiting: 'Waiting on prerequisite',
}

interface ClarificationCardProps {
  questions: ClarificationQuestion[]
  missingCount: number
  onOpen: (questionId: string) => void
}

function ClarificationCard({ questions, missingCount, onOpen }: ClarificationCardProps) {
  const [expanded, setExpanded] = useState(false)
  const first = questions[0]
  const remaining = questions.slice(1)
  return (
    <div className="rm-clarif">
      <header>
        <HelpCircle size={13} aria-hidden />
        <strong>Clarification needed</strong>
        {missingCount > 1 && <span className="rm-clarif-badge">{missingCount}</span>}
      </header>
      {first ? (
        <>
          <p>{first.question}</p>
          <div className="rm-clarif-actions">
            <button type="button" className="rm-clarif-view" onClick={() => onOpen(first.id)}>View question →</button>
            {remaining.length > 0 && (
              <button
                type="button"
                className="rm-clarif-more"
                onClick={() => setExpanded((prev) => !prev)}
                aria-expanded={expanded}
              >
                <ChevronDown size={12} style={{ transform: expanded ? 'rotate(180deg)' : undefined, transition: 'transform .15s' }} />
                {expanded ? 'Hide' : `+${remaining.length} more`}
              </button>
            )}
          </div>
          {expanded && remaining.length > 0 && (
            <ul className="rm-clarif-rest">
              {remaining.map((question) => (
                <li key={question.id}>
                  <button type="button" onClick={() => onOpen(question.id)}>{question.question}</button>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <p>A clarification is required before this task can proceed.</p>
      )}
    </div>
  )
}

interface TaskRowProps {
  task: ActionTask
  index: number
  status: TaskStatus
  stageLabel?: string
  selected: boolean
  blocked?: BlockedTask
  questionMap: Map<string, ClarificationQuestion>
  onSelect: (id: string) => void
  onOpenQuestion: (id: string) => void
}

function TaskRow({ task, index, status, stageLabel, selected, blocked, questionMap, onSelect, onOpenQuestion }: TaskRowProps) {
  const resolvedQuestions = blocked
    ? blocked.blocking_clarification_ids
        .map((id) => questionMap.get(id))
        .filter((item): item is ClarificationQuestion => Boolean(item))
    : []
  const missingCount = blocked ? (blocked.blocking_clarification_ids.length || resolvedQuestions.length) : 0
  return (
    <div className="rm-row">
      <button
        type="button"
        className={`rm-task rm-status-${status} ${selected ? 'is-selected' : ''}`}
        onClick={() => onSelect(task.id)}
      >
        <header className="rm-task-head">
          <span className="rm-step">{String(index).padStart(2, '0')}</span>
          <div className="rm-task-title">
            <h5>{task.title}</h5>
            {task.conditional && <span className="rm-stage">Conditional</span>}
            {task.preference && <span className="rm-stage">Client preference</span>}
            {stageLabel && <span className="rm-stage">{stageLabel}</span>}
          </div>
        </header>
        <p>{task.description}</p>
        <footer className="rm-task-foot">
          <span className="rm-cat">{task.category}</span>
          <span className={`rm-status-pill rm-status-${status}`}>{statusLabel[status]}</span>
        </footer>
      </button>
      <div className="rm-clarif-slot">
        {blocked && (
          <ClarificationCard
            questions={resolvedQuestions}
            missingCount={missingCount}
            onOpen={onOpenQuestion}
          />
        )}
      </div>
    </div>
  )
}

export function ActionPlan({ projectId, chatId, runId, tasks, questions, onOpenClarification }: Props) {
  const api = useApi()
  const [plan, setPlan] = useState<ActionBriefResult | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(tasks.length > 0)
  const [activeId, setActiveId] = useState<string | null>(null)
  const [peek, setPeek] = useState<ClarificationQuestion | null>(null)

  useEffect(() => {
    if (tasks.length === 0) return
    let active = true
    api.getActionBrief(projectId, chatId, runId)
      .then((result) => { if (active) { setPlan(result); setLoading(false) } })
      .catch((reason: Error) => { if (active) { setError(reason.message); setLoading(false) } })
    return () => { active = false }
  }, [api, projectId, chatId, runId, tasks.length])

  const questionMap = useMemo(() => new Map(questions.map((item) => [item.id, item])), [questions])
  const effectiveTasks = plan?.tasks?.length ? plan.tasks : tasks
  const taskMap = useMemo(() => new Map(effectiveTasks.map((task) => [task.id, task])), [effectiveTasks])
  const blockedById = useMemo(
    () => new Map(plan?.blocked_tasks.map((item) => [item.task.id, item]) ?? []),
    [plan],
  )
  const hasCycle = (plan?.cycle_task_ids.length ?? 0) > 0
  const levels = useMemo<string[][]>(() => {
    if (!plan || hasCycle) return []
    return plan.dependency_levels
  }, [plan, hasCycle])

  const stageById = useMemo(() => {
    const map = new Map<string, number>()
    levels.forEach((level, i) => level.forEach((id) => map.set(id, i + 1)))
    return map
  }, [levels])

  const orderedTasks = useMemo<ActionTask[]>(() => {
    const ordered = plan?.ordered_tasks?.length ? plan.ordered_tasks : effectiveTasks
    return ordered
  }, [plan, effectiveTasks])

  const waitingSet = useMemo(() => {
    if (!plan) return new Set<string>()
    const blocked = new Set(plan.blocked_tasks.map((item) => item.task.id))
    const waiting = new Set<string>()
    const walkFrom = (id: string) => {
      effectiveTasks.forEach((task) => {
        if (task.depends_on.includes(id) && !blocked.has(task.id) && !waiting.has(task.id)) {
          waiting.add(task.id)
          walkFrom(task.id)
        }
      })
    }
    blocked.forEach((id) => walkFrom(id))
    return waiting
  }, [plan, effectiveTasks])

  const openQuestion = useCallback((questionId: string) => {
    const question = questionMap.get(questionId)
    if (question) {
      setPeek(question)
      return
    }
    onOpenClarification?.(questionId)
  }, [questionMap, onOpenClarification])

  const toggleSelect = useCallback((id: string) => {
    setActiveId((prev) => (prev === id ? null : id))
  }, [])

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

  const readyCount = effectiveTasks.filter((task) => !blockedById.has(task.id) && !waitingSet.has(task.id)).length
  const blockedCount = blockedById.size
  const stageCount = levels.length
  const activeTask = activeId ? taskMap.get(activeId) : null
  const activeBlocker = activeId ? blockedById.get(activeId) : null

  const showFallback = !plan || hasCycle || levels.length === 0
  const rowsSource: ActionTask[] = showFallback ? orderedTasks : orderedTasks

  return (
    <section className="delivery-panel roadmap-panel" aria-label="Actionable draft roadmap">
      <div className="rm-header">
        <div>
          <h3>Actionable Draft</h3>
          <p>Your project execution roadmap</p>
        </div>
        <ul className="rm-summary" aria-label="Execution summary">
          <li><span>{effectiveTasks.length}</span>Tasks</li>
          <li><span>{stageCount}</span>Stages</li>
          <li><span>{readyCount}</span>Ready</li>
          <li className={blockedCount > 0 ? 'has-blocked' : undefined}><span>{blockedCount}</span>Blocked</li>
        </ul>
      </div>

      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Building execution roadmap…</p>}
      {error && <p role="alert" className="message-banner error-banner">Could not load the execution roadmap: {error}. Showing saved order below.</p>}

      {plan && (plan.validation_errors.length > 0 || hasCycle) && (
        <div className="analysis-warning-card">
          <div>
            <AlertTriangle size={14} className="warning-icon" aria-hidden />
            <div>
              <strong>Review task dependencies</strong>
              <p>{hasCycle ? 'A dependency cycle was detected; the roadmap falls back to list order.' : 'The planner reported validation issues.'}</p>
            </div>
          </div>
          <ul>
            {plan.validation_errors.map((item, index) => <li key={index}>{item}</li>)}
            {hasCycle && <li>Cycle touches {plan.cycle_task_ids.length} {plan.cycle_task_ids.length === 1 ? 'task' : 'tasks'}.</li>}
          </ul>
        </div>
      )}

      <div className="rm-columns" aria-hidden>
        <span>Execution order</span>
        <span>Blocking clarifications</span>
      </div>

      <div className="rm-roadmap">
        {rowsSource.map((task, index) => {
          const blocked = blockedById.get(task.id)
          const status: TaskStatus = blocked ? 'blocked' : waitingSet.has(task.id) ? 'waiting' : 'ready'
          const stageIndex = stageById.get(task.id)
          const stageLabel = !showFallback && stageIndex ? `Stage ${stageIndex}` : undefined
          return (
            <TaskRow
              key={task.id}
              task={task}
              index={index + 1}
              status={status}
              stageLabel={stageLabel}
              selected={activeId === task.id}
              blocked={blocked}
              questionMap={questionMap}
              onSelect={toggleSelect}
              onOpenQuestion={openQuestion}
            />
          )
        })}
      </div>

      {activeTask && (
        <aside className="rm-inspector" aria-label={`Details for ${activeTask.title}`}>
          <header>
            <div>
              <span className="rm-cat">{activeTask.category}</span>
              <h4>{activeTask.title}</h4>
            </div>
            <button type="button" aria-label="Close details" onClick={() => setActiveId(null)}><X size={16} /></button>
          </header>
          <p>{activeTask.description}</p>
          {activeTask.depends_on.length > 0 && (
            <div className="rm-inspector-row">
              <strong>Depends on</strong>
              <div>{activeTask.depends_on.map((id) => <span key={id} className="dep-chip">{taskMap.get(id)?.title ?? id}</span>)}</div>
            </div>
          )}
          {activeTask.requirement_ids.length > 0 && (
            <div className="rm-inspector-row">
              <strong>Requirements</strong>
              <div>{activeTask.requirement_ids.map((id) => <span key={id} className="req-chip">{id.slice(0, 8)}</span>)}</div>
            </div>
          )}
          {activeBlocker && (
            <div className="rm-inspector-block">
              <strong>Blocked by clarification</strong>
              <p>{activeBlocker.reason || 'A clarification is required before this task can start.'}</p>
              {activeBlocker.blocking_clarification_ids.map((id) => {
                const question = questionMap.get(id)
                return (
                  <button
                    key={id}
                    type="button"
                    className="blocked-question-link"
                    onClick={() => openQuestion(id)}
                  >
                    <HelpCircle size={12} /> {question?.question ?? `Question ${id}`}
                  </button>
                )
              })}
            </div>
          )}
        </aside>
      )}

      {peek && (
        <div className="rm-peek" role="dialog" aria-label="Clarification question">
          <header>
            <span className="rm-cat">Clarification</span>
            <button type="button" aria-label="Close" onClick={() => setPeek(null)}><X size={14} /></button>
          </header>
          <p>{peek.question}</p>
          {onOpenClarification && (
            <footer>
              <button
                type="button"
                className="rm-clarif-view"
                onClick={() => {
                  const id = peek.id
                  setPeek(null)
                  onOpenClarification(id)
                }}
              >
                Open in questions →
              </button>
            </footer>
          )}
        </div>
      )}
    </section>
  )
}
