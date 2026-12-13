import { memo, useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, HelpCircle, ChevronDown, X, Flag, CircleCheckBig } from 'lucide-react'
import {
  Background,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useApi } from '../lib/hooks'
import type { ActionTask, ClarificationQuestion } from '../types/api'
import type { ActionBriefResult, BlockedTask } from '../types/engines'

interface Props {
  projectId: string
  chatId: string
  runId: string
  tasks: ActionTask[]
  questions: ClarificationQuestion[]
}

type TaskStatus = 'ready' | 'blocked' | 'waiting'

const TASK_W = 280
const CLARIF_W = 260
const LEVEL_GAP = 210
const COL_GAP_PLAIN = 40
const COL_GAP_CLARIF = 340

interface TaskNodeData {
  task: ActionTask
  index: number
  status: TaskStatus
  selected: boolean
  onSelect: () => void
  [key: string]: unknown
}

interface ClarifNodeData {
  taskId: string
  questions: ClarificationQuestion[]
  missingCount: number
  onOpen: (questionId: string) => void
  [key: string]: unknown
}

interface MilestoneNodeData {
  label: string
  kind: 'start' | 'end'
  [key: string]: unknown
}

const statusLabel: Record<TaskStatus, string> = {
  ready: 'Ready',
  blocked: 'Awaiting clarification',
  waiting: 'Waiting on prerequisite',
}

const TaskNode = memo(({ data }: NodeProps<Node<TaskNodeData>>) => {
  const { task, index, status, selected, onSelect } = data
  return (
    <div
      className={`fg-task fg-status-${status} ${selected ? 'is-selected' : ''}`}
      onClick={onSelect}
      role="button"
      tabIndex={0}
      onKeyDown={(event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onSelect() } }}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
      <Handle id="side" type="source" position={Position.Right} isConnectable={false} style={{ opacity: 0 }} />
      <header className="fg-task-head">
        <span className="fg-step">{String(index).padStart(2, '0')}</span>
        <h5>{task.title}</h5>
      </header>
      <p>{task.description}</p>
      <footer className="fg-task-foot">
        <span className="fg-cat">{task.category}</span>
        <span className={`fg-status-pill fg-status-${status}`}>{statusLabel[status]}</span>
      </footer>
    </div>
  )
})
TaskNode.displayName = 'TaskNode'

const ClarificationNode = memo(({ data }: NodeProps<Node<ClarifNodeData>>) => {
  const { questions, missingCount, onOpen } = data
  const [expanded, setExpanded] = useState(false)
  const first = questions[0]
  const remaining = questions.slice(1)
  return (
    <div className="fg-clarif">
      <Handle id="side" type="target" position={Position.Left} isConnectable={false} style={{ opacity: 0 }} />
      <header>
        <HelpCircle size={13} aria-hidden />
        <strong>Clarification needed</strong>
        {missingCount > 1 && <span className="fg-clarif-badge">{missingCount}</span>}
      </header>
      {first ? (
        <>
          <p>{first.question}</p>
          <div className="fg-clarif-actions">
            <button type="button" className="fg-clarif-view" onClick={() => onOpen(first.id)}>View question →</button>
            {remaining.length > 0 && (
              <button
                type="button"
                className="fg-clarif-more"
                onClick={() => setExpanded((prev) => !prev)}
                aria-expanded={expanded}
              >
                <ChevronDown size={12} style={{ transform: expanded ? 'rotate(180deg)' : undefined, transition: 'transform .15s' }} />
                {expanded ? 'Hide' : `+${remaining.length} more`}
              </button>
            )}
          </div>
          {expanded && remaining.length > 0 && (
            <ul className="fg-clarif-rest">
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
})
ClarificationNode.displayName = 'ClarificationNode'

const MilestoneNode = memo(({ data }: NodeProps<Node<MilestoneNodeData>>) => (
  <div className={`fg-milestone fg-milestone-${data.kind}`}>
    {data.kind === 'start' ? <Flag size={14} aria-hidden /> : <CircleCheckBig size={14} aria-hidden />}
    <span>{data.label}</span>
    {data.kind === 'start'
      ? <Handle type="source" position={Position.Bottom} isConnectable={false} />
      : <Handle type="target" position={Position.Top} isConnectable={false} />}
  </div>
))
MilestoneNode.displayName = 'MilestoneNode'

const nodeTypes = { task: TaskNode, clarif: ClarificationNode, milestone: MilestoneNode }

interface LayoutResult {
  nodes: Node[]
  edges: Edge[]
  width: number
  height: number
}

function buildLayout(args: {
  tasks: ActionTask[]
  orderedIds: string[]
  levels: string[][]
  blockedById: Map<string, BlockedTask>
  questionMap: Map<string, ClarificationQuestion>
  activeId: string | null
  waitingSet: Set<string>
  onSelect: (id: string) => void
  onOpenQuestion: (id: string) => void
}): LayoutResult {
  const { tasks, orderedIds, levels, blockedById, questionMap, activeId, waitingSet, onSelect, onOpenQuestion } = args
  const taskById = new Map(tasks.map((task) => [task.id, task]))
  const indexById = new Map(orderedIds.map((id, i) => [id, i + 1]))

  const nodes: Node[] = []
  const edges: Edge[] = []

  const taskPositions = new Map<string, { x: number; y: number }>()

  let maxWidth = 0
  const topMilestoneY = 0
  const firstLevelY = 140

  levels.forEach((levelIds, levelIndex) => {
    const widths = levelIds.map((id) => blockedById.has(id) ? (TASK_W + COL_GAP_CLARIF + CLARIF_W) : TASK_W)
    const gap = COL_GAP_PLAIN
    const totalWidth = widths.reduce((sum, w) => sum + w, 0) + gap * Math.max(0, levelIds.length - 1)
    maxWidth = Math.max(maxWidth, totalWidth)
    let cursor = -totalWidth / 2
    levelIds.forEach((taskId, j) => {
      const task = taskById.get(taskId)
      if (!task) return
      const x = cursor
      const y = firstLevelY + levelIndex * LEVEL_GAP
      taskPositions.set(taskId, { x, y })
      const blocked = blockedById.get(taskId)
      const status: TaskStatus = blocked ? 'blocked' : waitingSet.has(taskId) ? 'waiting' : 'ready'
      nodes.push({
        id: taskId,
        type: 'task',
        position: { x, y },
        data: {
          task,
          index: indexById.get(taskId) ?? 0,
          status,
          selected: activeId === taskId,
          onSelect: () => onSelect(taskId),
        } satisfies TaskNodeData,
        draggable: false,
        selectable: false,
      })

      if (blocked) {
        const blockingIds = blocked.blocking_clarification_ids
        const resolvedQuestions = blockingIds
          .map((id) => questionMap.get(id))
          .filter((item): item is ClarificationQuestion => Boolean(item))
        const clarifX = x + TASK_W + COL_GAP_CLARIF - 60
        const clarifY = y + 10
        const clarifId = `clarif-${taskId}`
        nodes.push({
          id: clarifId,
          type: 'clarif',
          position: { x: clarifX, y: clarifY },
          data: {
            taskId,
            questions: resolvedQuestions,
            missingCount: blockingIds.length || resolvedQuestions.length,
            onOpen: onOpenQuestion,
          } satisfies ClarifNodeData,
          draggable: false,
          selectable: false,
        })
        edges.push({
          id: `eq-${taskId}`,
          source: clarifId,
          target: taskId,
          sourceHandle: 'side',
          targetHandle: 'side',
          type: 'default',
          style: { stroke: '#d4a04b', strokeWidth: 1.5, strokeDasharray: '5 4' },
          markerEnd: { type: MarkerType.ArrowClosed, color: '#d4a04b' },
        })
      }
      cursor += widths[j] + gap
    })
  })

  const levelCount = levels.length
  const totalHeight = firstLevelY + levelCount * LEVEL_GAP + 120

  const dependents = new Map<string, number>()
  tasks.forEach((task) => dependents.set(task.id, 0))
  tasks.forEach((task) => {
    task.depends_on.forEach((dep) => {
      dependents.set(dep, (dependents.get(dep) ?? 0) + 1)
    })
  })

  const firstLevel = levels[0] ?? []
  const leafTasks = tasks.filter((task) => (dependents.get(task.id) ?? 0) === 0).map((task) => task.id)

  nodes.push({
    id: '__start__',
    type: 'milestone',
    position: { x: -110, y: topMilestoneY },
    data: { label: 'Project start', kind: 'start' } satisfies MilestoneNodeData,
    draggable: false,
    selectable: false,
  })
  nodes.push({
    id: '__end__',
    type: 'milestone',
    position: { x: -110, y: firstLevelY + levelCount * LEVEL_GAP + 10 },
    data: { label: 'Delivery milestone', kind: 'end' } satisfies MilestoneNodeData,
    draggable: false,
    selectable: false,
  })

  firstLevel.forEach((taskId) => {
    edges.push({
      id: `es-${taskId}`,
      source: '__start__',
      target: taskId,
      type: 'smoothstep',
      style: { stroke: '#c7b5e2', strokeWidth: 1.5 },
      markerEnd: { type: MarkerType.ArrowClosed, color: '#c7b5e2' },
    })
  })
  leafTasks.forEach((taskId) => {
    edges.push({
      id: `ee-${taskId}`,
      source: taskId,
      target: '__end__',
      type: 'smoothstep',
      style: { stroke: '#c7b5e2', strokeWidth: 1.5 },
      markerEnd: { type: MarkerType.ArrowClosed, color: '#c7b5e2' },
    })
  })

  tasks.forEach((task) => {
    task.depends_on.forEach((dep) => {
      if (!taskById.has(dep)) return
      const isActive = activeId === task.id || activeId === dep
      edges.push({
        id: `et-${dep}-${task.id}`,
        source: dep,
        target: task.id,
        type: 'smoothstep',
        animated: isActive,
        style: { stroke: isActive ? '#6b12cf' : '#c7b5e2', strokeWidth: isActive ? 2 : 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, color: isActive ? '#6b12cf' : '#c7b5e2' },
      })
    })
  })

  return { nodes, edges, width: maxWidth, height: totalHeight }
}

export function ActionPlan({ projectId, chatId, runId, tasks, questions }: Props) {
  const api = useApi()
  const navigate = useNavigate()
  const { projectId: urlProject, chatId: urlChat, runId: urlRun } = useParams()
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

  const orderedIds = useMemo(() => {
    const ordered = plan?.ordered_tasks?.length ? plan.ordered_tasks : effectiveTasks
    return ordered.map((task) => task.id)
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
    const target = `/app/p/${urlProject ?? projectId}/c/${urlChat ?? chatId}/r/${urlRun ?? runId}/questions`
    navigate(target, { state: { focusQuestionId: questionId } })
  }, [questionMap, navigate, urlProject, projectId, urlChat, chatId, urlRun, runId])

  const goToQuestionPage = useCallback((questionId: string) => {
    const target = `/app/p/${urlProject ?? projectId}/c/${urlChat ?? chatId}/r/${urlRun ?? runId}/questions`
    navigate(target, { state: { focusQuestionId: questionId } })
  }, [navigate, urlProject, projectId, urlChat, chatId, urlRun, runId])

  const toggleSelect = useCallback((id: string) => {
    setActiveId((prev) => (prev === id ? null : id))
  }, [])

  const layout = useMemo(() => {
    if (tasks.length === 0 || hasCycle || levels.length === 0) {
      return { nodes: [], edges: [], width: 0, height: 0 }
    }
    return buildLayout({
      tasks: effectiveTasks,
      orderedIds,
      levels,
      blockedById,
      questionMap,
      activeId,
      waitingSet,
      onSelect: toggleSelect,
      onOpenQuestion: openQuestion,
    })
  }, [tasks.length, hasCycle, levels, effectiveTasks, orderedIds, blockedById, questionMap, activeId, waitingSet, toggleSelect, openQuestion])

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

  return (
    <section className="delivery-panel flowgraph-panel" aria-label="Actionable draft flowchart">
      <div className="fg-header">
        <div>
          <h3>Actionable Draft</h3>
          <p>Your project execution roadmap</p>
        </div>
        <ul className="fg-summary" aria-label="Execution summary">
          <li><span>{effectiveTasks.length}</span>Tasks</li>
          <li><span>{stageCount}</span>Stages</li>
          <li><span>{readyCount}</span>Ready</li>
          <li className={blockedCount > 0 ? 'has-blocked' : undefined}><span>{blockedCount}</span>Blocked</li>
        </ul>
      </div>

      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Building dependency view…</p>}
      {error && <p role="alert" className="message-banner error-banner">Could not load the dependency view: {error}. Showing saved order below.</p>}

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

      {(!plan || hasCycle || levels.length === 0) ? (
        <ol className="fg-fallback-list">
          {(plan?.ordered_tasks?.length ? plan.ordered_tasks : effectiveTasks).map((task, index) => {
            const blocked = blockedById.get(task.id)
            return (
              <li key={task.id} className={blocked ? 'blocked' : undefined}>
                <span className="fg-step">{String(index + 1).padStart(2, '0')}</span>
                <div>
                  <strong>{task.title}</strong>
                  <p>{task.description}</p>
                  {blocked && <small>Awaiting clarification</small>}
                </div>
              </li>
            )
          })}
        </ol>
      ) : (
        <>
          <div className="fg-legend" aria-hidden>
            <span><em className="fg-legend-swatch fg-legend-exec" /> Execution dependency</span>
            <span><em className="fg-legend-swatch fg-legend-clarif" /> Clarification dependency</span>
          </div>
          <div className="fg-canvas" role="img" aria-label="Task dependency flowchart">
            <ReactFlow
              nodes={layout.nodes}
              edges={layout.edges}
              nodeTypes={nodeTypes}
              fitView
              fitViewOptions={{ padding: 0.18 }}
              minZoom={0.3}
              maxZoom={1.4}
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={false}
              panOnScroll
              zoomOnDoubleClick={false}
              proOptions={{ hideAttribution: true }}
            >
              <Background color="#e9e2f1" gap={16} />
            </ReactFlow>
          </div>
        </>
      )}

      {activeTask && (
        <aside className="fg-inspector" aria-label={`Details for ${activeTask.title}`}>
          <header>
            <div>
              <span className="fg-cat">{activeTask.category}</span>
              <h4>{activeTask.title}</h4>
            </div>
            <button type="button" aria-label="Close details" onClick={() => setActiveId(null)}><X size={16} /></button>
          </header>
          <p>{activeTask.description}</p>
          {activeTask.depends_on.length > 0 && (
            <div className="fg-inspector-row">
              <strong>Depends on</strong>
              <div>{activeTask.depends_on.map((id) => <span key={id} className="dep-chip">{taskMap.get(id)?.title ?? id}</span>)}</div>
            </div>
          )}
          {activeTask.requirement_ids.length > 0 && (
            <div className="fg-inspector-row">
              <strong>Requirements</strong>
              <div>{activeTask.requirement_ids.map((id) => <span key={id} className="req-chip">{id.slice(0, 8)}</span>)}</div>
            </div>
          )}
          {activeBlocker && (
            <div className="fg-inspector-block">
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
        <div className="fg-peek" role="dialog" aria-label="Clarification question">
          <header>
            <span className="fg-cat">Clarification</span>
            <button type="button" aria-label="Close" onClick={() => setPeek(null)}><X size={14} /></button>
          </header>
          <p>{peek.question}</p>
          <footer>
            <button type="button" className="fg-clarif-view" onClick={() => { const id = peek.id; setPeek(null); goToQuestionPage(id) }}>Open in questions →</button>
          </footer>
        </div>
      )}
    </section>
  )
}
