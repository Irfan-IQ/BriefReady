import fixture from '../../../shared/fixtures/analysis-full-pipeline.json'
import type {
  ActionTask,
  AnalysisResponse,
  AnalysisRunSummary,
  BriefVersion,
  Chat,
  ClarificationQuestion,
  ClientInput,
  StatelessAnalysisRequest,
  ExtractedRequirement,
  Project,
  ProjectKnowledge,
} from '../types/api'
import type { GuestAnalysisRun, GuestMigrateResponse, GuestSnapshot } from '../types/auth'
import type {
  ActionBriefResult,
  BlockedTask,
  ClarificationRankingResult,
  ClarificationWeights,
  GraphEdge,
  GraphNode,
  RankedClarification,
  TechnologyRecommendationResult,
  TechnologyWeights,
} from '../types/engines'
import { deriveChatTitle } from './titles'
import type { BriefReadyApi, QuickAnalysisResult } from './api'
import type { ProjectVersionDetail, ProjectVersionHistory, VersionComparison } from '../types/projectVersions'
import { readAnalysisStream } from './analysisStream'

export const GUEST_STORAGE_KEY = 'briefready:guest:v1'
const QUICK_TOKEN_STORAGE_KEY = 'briefready:guest:quick-tokens:v1'
const QUICK_TOKEN_TTL_MS = 24 * 60 * 60 * 1000

interface GuestQuickToken {
  token: string
  project_id: string | null
  chat_id: string
  run_id: string
  created_at: string
}

function loadQuickTokens(): GuestQuickToken[] {
  try {
    const raw = localStorage.getItem(QUICK_TOKEN_STORAGE_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw) as GuestQuickToken[]
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveQuickTokens(tokens: GuestQuickToken[]): void {
  try {
    localStorage.setItem(QUICK_TOKEN_STORAGE_KEY, JSON.stringify(tokens))
  } catch {
    // ignore quota errors
  }
}
const MAX_SNAPSHOT_CHARS = 4 * 1024 * 1024
const TRUNCATION_WARNING = 'Older run data was trimmed to save space — sign up to keep full history.'

const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'
const isMockEnv = import.meta.env.VITE_USE_MOCK_API !== 'false'

const now = () => new Date().toISOString()
const newId = () => crypto.randomUUID()

function emptySnapshot(): GuestSnapshot {
  return {
    version: 1,
    migration_token: '',
    projects: [],
    chats: {},
    analyses: {},
    briefs: {},
    knowledge: {},
    shared_context: {},
  }
}

function loadSnapshot(): GuestSnapshot {
  try {
    const raw = localStorage.getItem(GUEST_STORAGE_KEY)
    if (!raw) return emptySnapshot()
    const parsed = JSON.parse(raw) as Partial<GuestSnapshot>
    if (parsed.version !== 1) return emptySnapshot()
    return {
      version: 1,
      migration_token: typeof parsed.migration_token === 'string' ? parsed.migration_token : '',
      projects: Array.isArray(parsed.projects) ? parsed.projects : [],
      chats: parsed.chats && typeof parsed.chats === 'object' ? parsed.chats : {},
      analyses: parsed.analyses && typeof parsed.analyses === 'object' ? parsed.analyses : {},
      briefs: parsed.briefs && typeof parsed.briefs === 'object' ? parsed.briefs : {},
      knowledge: parsed.knowledge && typeof parsed.knowledge === 'object' ? parsed.knowledge : {},
      shared_context: parsed.shared_context && typeof parsed.shared_context === 'object' ? parsed.shared_context : {},
    }
  } catch {
    return emptySnapshot()
  }
}

export function readGuestSnapshot(): GuestSnapshot | null {
  const snapshot = loadSnapshot()
  if ((snapshot.projects.length === 0 && Object.values(snapshot.chats).every((items) => items.length === 0)) || !snapshot.migration_token) return null
  return snapshot
}

function clearGuestQuickTokens(): void {
  try { localStorage.removeItem(QUICK_TOKEN_STORAGE_KEY) } catch { /* ignore */ }
}

export function clearGuestSnapshot(): void {
  clearGuestQuickTokens()
  return _clearGuestSnapshotInner()
}

function _clearGuestSnapshotInner(): void {
  localStorage.removeItem(GUEST_STORAGE_KEY)
}

export function remapPathnameWithMigration(pathname: string, idMap: GuestMigrateResponse): string {
  const standalone = /^\/app\/c\/([^/]+)(?:\/r\/([^/]+)(?:\/.*)?)?$/.exec(pathname)
  if (standalone) {
    const [, chatId, runId] = standalone
    const nextChat = idMap.chats[chatId] ?? chatId
    if (!runId) return `/app/c/${nextChat}`
    const nextRun = idMap.analyses[runId] ?? runId
    return `/app/c/${nextChat}/r/${nextRun}`
  }
  const match = /^\/app\/p\/([^/]+)(?:\/c\/([^/]+)(?:\/r\/([^/]+)(?:\/.*)?)?)?$/.exec(pathname)
  if (!match) return pathname
  const [, projId, chatId, runId] = match
  const nextProj = idMap.projects[projId] ?? projId
  const nextChat = chatId ? (idMap.chats[chatId] ?? chatId) : undefined
  const nextRun = runId ? (idMap.analyses[runId] ?? runId) : undefined
  let remapped = `/app/p/${nextProj}`
  if (nextChat) remapped += `/c/${nextChat}`
  if (nextRun) remapped += `/r/${nextRun}`
  return remapped
}

function compactIfNeeded(snapshot: GuestSnapshot, protectedRunId?: string): string {
  let serialized = JSON.stringify(snapshot)
  if (serialized.length <= MAX_SNAPSHOT_CHARS) return serialized

  const candidates: GuestAnalysisRun[] = []
  for (const runs of Object.values(snapshot.analyses)) {
    for (const run of runs) {
      if (!run.truncated && run.id !== protectedRunId) {
        candidates.push(run)
      }
    }
  }
  candidates.sort((a, b) => a.created_at.localeCompare(b.created_at))

  for (const run of candidates) {
    const warnings = run.response.warnings.includes(TRUNCATION_WARNING)
      ? run.response.warnings
      : [TRUNCATION_WARNING, ...run.response.warnings]
    run.truncated = true
    run.response = {
      ...run.response,
      analysis_status: 'degraded',
      warnings,
      input: {
        ...run.response.input,
        text: run.response.input.text.slice(0, 160),
      },
      extractor_results: [],
      tasks: [],
      stack_candidates: [],
    }
    serialized = JSON.stringify(snapshot)
    if (serialized.length <= MAX_SNAPSHOT_CHARS) break
  }
  return serialized
}

function saveSnapshot(snapshot: GuestSnapshot, protectedRunId?: string): void {
  if (!snapshot.migration_token) {
    snapshot.migration_token = newId()
  }
  const serialized = compactIfNeeded(snapshot, protectedRunId)
  localStorage.setItem(GUEST_STORAGE_KEY, serialized)
}

function requireItem<T>(item: T | undefined, label: string): T {
  if (!item) throw new Error(`${label} not found`)
  return item
}

function computeKnowledge(snapshot: GuestSnapshot, projectId: string, chatId?: string): ProjectKnowledge {
  const projectChats = (snapshot.chats[projectId] ?? []).filter((chat) => !chatId || chat.id === chatId)
  const runs = projectChats.flatMap((chat) => snapshot.analyses[chat.id] ?? [])
  runs.sort((a, b) => a.created_at.localeCompare(b.created_at))
  const latestRun = runs.at(-1)
  const latestBrief = latestRun
    ? [...(snapshot.briefs[latestRun.id] ?? [])].sort((a, b) => b.version - a.version)[0]?.content ??
      latestRun.response.brief_markdown
    : ''

  const confirmed = new Map<string, ExtractedRequirement>()
  const unresolved = new Map<string, ExtractedRequirement>()
  const questions = new Map<string, ClarificationQuestion>()

  for (const run of runs) {
    for (const req of run.response.requirements) {
      const key = req.statement.toLowerCase().trim().replace(/\.$/, '')
      if (req.status === 'confirmed') {
        confirmed.set(key, req)
        unresolved.delete(key)
      } else if (!confirmed.has(key)) {
        unresolved.set(key, req)
      }
    }
    for (const question of run.response.questions) {
      questions.set(question.question.toLowerCase().trim(), question)
    }
  }

  return {
    project_id: projectId,
    shared_context: snapshot.shared_context[projectId] ?? '',
    confirmed_requirements: [...confirmed.values()],
    unresolved_requirements: [...unresolved.values()],
    open_questions: [...questions.values()],
    latest_brief_markdown: latestBrief,
  }
}

function fallbackAnalysis(input: ClientInput, runId: string): AnalysisResponse {
  if (input.text === fixture.input.text) {
    return { ...(fixture as AnalysisResponse), analysis_id: runId, input }
  }
  return {
    analysis_id: runId,
    chat_title: deriveChatTitle(input.text),
    analysis_status: 'degraded',
    warnings: ['No fixture analysis exists for this request.'],
    input,
    requirements: [],
    extractor_results: [{ extractor: 'gemini', requirements: [], warnings: ['Offline sample mode only analyzes the prefilled sample request.'] }],
    questions: [],
    tasks: [],
    stack_candidates: [],
    brief_markdown: '# Draft brief\n\nNo analysis is available for this text in offline sample mode. Connect the backend to analyze it.\n',
  }
}

async function runStatelessAnalysis(input: ClientInput, runId: string, projectContext = '',
                                    onProgress?: (stage: string) => void): Promise<AnalysisResponse> {
  if (isMockEnv) {
    return fallbackAnalysis(input, runId)
  }
  let response: Response
  try {
    response = await fetch(`${baseUrl}/api/v1/analyze/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(projectContext ? { input, project_context: projectContext } satisfies StatelessAnalysisRequest : input),
    })
  } catch {
    throw new Error('Cannot reach the BriefReady API. Check that the backend is running.')
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { error?: { message?: string } } | null
    throw new Error(body?.error?.message || `Analysis failed (${response.status})`)
  }
  const parsed = await readAnalysisStream(response, onProgress)
  return { ...parsed, analysis_id: runId }
}

function mergeCarriedKnowledge(current: AnalysisResponse, knowledge: ProjectKnowledge): AnalysisResponse {
  if (knowledge.confirmed_requirements.length === 0) return current
  const existingKeys = new Set(
    current.requirements.map((req) => req.statement.toLowerCase().trim().replace(/\.$/, '')),
  )
  const carried: ExtractedRequirement[] = []
  for (const prev of knowledge.confirmed_requirements) {
    const normalized = prev.statement.toLowerCase().trim().replace(/\.$/, '')
    if (existingKeys.has(normalized)) continue
    carried.push({
      id: `carry-${prev.id}`,
      category: prev.category,
      statement: prev.statement.startsWith('Previously confirmed:')
        ? prev.statement
        : `Previously confirmed: ${prev.statement}`,
      status: 'missing',
      confidence: prev.confidence,
      evidence: [],
    })
  }
  if (carried.length === 0) return current
  return {
    ...current,
    warnings: [
      ...current.warnings,
      `Carried ${carried.length} confirmed requirement${carried.length === 1 ? '' : 's'} from earlier analyses for review.`,
    ],
    requirements: [...current.requirements, ...carried],
  }
}

function rankQuestionsLocally(
  questions: ClarificationQuestion[],
  requirements: ExtractedRequirement[],
  weights: ClarificationWeights,
): ClarificationRankingResult {
  if (questions.length === 0) return { ranked: [], warnings: [] }
  const reqById = new Map(requirements.map((item) => [item.id, item]))
  const criteria = ['business_impact', 'dependency_blocking', 'urgency', 'scope_ambiguity', 'rework_risk'] as const
  const totalWeight = criteria.reduce((sum, key) => sum + Math.max(0, weights[key]), 0) || 1
  const normalizedWeights: Record<string, number> = {}
  for (const key of criteria) {
    normalizedWeights[key] = Math.max(0, weights[key]) / totalWeight
  }

  const rawScores = questions.map((q) => {
    const linked = q.requirement_ids.map((id) => reqById.get(id)).filter((r): r is ExtractedRequirement => !!r)
    const hasDeliverable = linked.some((r) => r.category === 'deliverable' || r.category === 'constraint')
    const hasDeadline = linked.some((r) => r.category === 'deadline')
    const priorityFactor = q.priority === 1 ? 1.0 : q.priority === 2 ? 0.65 : 0.35
    const scores: Record<string, number> = {
      business_impact: Math.min(1, priorityFactor * 0.7 + (hasDeliverable ? 0.3 : 0.1)),
      dependency_blocking: q.blocking ? 1.0 : 0.25,
      urgency: Math.min(1, (hasDeadline ? 0.5 : 0.15) + priorityFactor * 0.5),
      scope_ambiguity: q.ambiguity === 'conflict' ? 1.0 : q.ambiguity === 'missing' ? 0.8 : 0.6,
      rework_risk: Math.min(1, (q.blocking ? 0.45 : 0.15) + (q.ambiguity === 'conflict' ? 0.45 : 0.25)),
    }
    const weighted = criteria.reduce((sum, key) => sum + scores[key] * normalizedWeights[key], 0)
    return { q, scores, weighted }
  })

  rawScores.sort((a, b) => b.weighted - a.weighted || a.q.priority - b.q.priority)
  const ranked: RankedClarification[] = rawScores.map((entry, idx) => {
    const priority_category = entry.weighted >= 0.7 ? 'high' : entry.weighted >= 0.45 ? 'medium' : 'low'
    return {
      question_id: entry.q.id,
      question: entry.q.question,
      rank: idx + 1,
      score: Number(entry.weighted.toFixed(4)),
      criterion_scores: entry.scores,
      weights: normalizedWeights,
      priority_category,
      explanation: entry.q.blocking
        ? 'Blocks downstream implementation until clarified.'
        : 'Clarifies open scope before finalising the brief.',
    }
  })

  return { ranked, warnings: [] }
}

function buildActionBriefLocally(
  tasks: ActionTask[],
  requirements: ExtractedRequirement[],
  questions: ClarificationQuestion[],
): ActionBriefResult {
  if (tasks.length === 0) {
    return {
      tasks: [],
      ordered_tasks: [],
      nodes: [],
      edges: [],
      dependency_levels: [],
      parallel_groups: [],
      blocked_tasks: [],
      cycle_task_ids: [],
      validation_errors: [],
    }
  }
  const taskById = new Map(tasks.map((t) => [t.id, t]))
  const validationErrors: string[] = []
  const inDegree = new Map<string, number>()
  const dependents = new Map<string, string[]>()
  const edges: GraphEdge[] = []

  for (const task of tasks) {
    inDegree.set(task.id, 0)
    dependents.set(task.id, [])
  }

  for (const task of tasks) {
    const seen = new Set<string>()
    for (const dep of task.depends_on) {
      if (dep === task.id || !taskById.has(dep) || seen.has(dep)) {
        validationErrors.push(`Skipped invalid dependency ${dep} on task ${task.id}`)
        continue
      }
      seen.add(dep)
      edges.push({ source: dep, target: task.id })
      inDegree.set(task.id, (inDegree.get(task.id) ?? 0) + 1)
      dependents.get(dep)!.push(task.id)
    }
  }

  const levels: string[][] = []
  let frontier = tasks.filter((t) => (inDegree.get(t.id) ?? 0) === 0).map((t) => t.id)
  const orderedIds: string[] = []
  const levelOf = new Map<string, number>()

  while (frontier.length > 0) {
    const levelIndex = levels.length
    levels.push(frontier)
    const nextFrontier: string[] = []
    for (const id of frontier) {
      orderedIds.push(id)
      levelOf.set(id, levelIndex)
      for (const child of dependents.get(id) ?? []) {
        const nextDeg = (inDegree.get(child) ?? 1) - 1
        inDegree.set(child, nextDeg)
        if (nextDeg === 0) nextFrontier.push(child)
      }
    }
    frontier = nextFrontier
  }

  const cycleTaskIds = tasks.filter((t) => !levelOf.has(t.id)).map((t) => t.id)
  const unresolvedReqIds = new Set(
    requirements.filter((r) => r.status !== 'confirmed').map((r) => r.id),
  )
  const blockingQuestionIds = new Set(questions.filter((q) => q.blocking).map((q) => q.id))

  const blockedTasks: BlockedTask[] = []
  const blockedIdSet = new Set<string>()
  for (const id of [...orderedIds, ...cycleTaskIds]) {
    const task = taskById.get(id)!
    const blockingClars = task.blocking_clarification_ids.filter((id) => blockingQuestionIds.has(id) || questions.some((q) => q.id === id))
    const blockingReqs = task.requirement_ids.filter((id) => unresolvedReqIds.has(id))
    const blockingDeps = task.depends_on.filter((id) => blockedIdSet.has(id))
    if (blockingClars.length || blockingReqs.length || blockingDeps.length || cycleTaskIds.includes(id)) {
      blockedIdSet.add(task.id)
      blockedTasks.push({
        task,
        blocking_requirement_ids: blockingReqs,
        blocking_clarification_ids: blockingClars,
        blocking_task_ids: blockingDeps,
        reason: blockingClars.length > 0
          ? 'Waiting on blocking client clarification.'
          : blockingReqs.length ? 'Waiting on an unresolved requirement.'
          : cycleTaskIds.includes(id) ? 'Cyclic dependency.' : 'Depends on an earlier blocked task.',
      })
    }
  }

  const orderedTasks = cycleTaskIds.length > 0 ? tasks : orderedIds.map((id) => taskById.get(id)!)
  const nodes: GraphNode[] = tasks.map((task) => ({
    id: task.id,
    title: task.title,
    level: levelOf.get(task.id) ?? 0,
    category: task.category,
    blocked: blockedIdSet.has(task.id),
  }))

  return {
    tasks,
    ordered_tasks: orderedTasks,
    nodes,
    edges,
    dependency_levels: cycleTaskIds.length > 0 ? [] : levels,
    parallel_groups: levels.filter((group) => group.length > 1),
    blocked_tasks: blockedTasks,
    cycle_task_ids: cycleTaskIds,
    validation_errors: validationErrors,
  }
}

function rerankTechnologyLocally(
  run: GuestAnalysisRun,
  weights: TechnologyWeights,
): TechnologyRecommendationResult {
  const candidates = run.response.stack_candidates
  if (candidates.length === 0 || run.response.input.project_type !== 'software') {
    return { ranked_candidates: [], warnings: [] }
  }
  const keys = [
    'dev_speed',
    'deployment_simplicity',
    'scalability',
    'cost_efficiency',
    'maintainability',
    'team_familiarity',
  ] as const
  const total = keys.reduce((sum, key) => sum + Math.max(0, weights[key]), 0) || 1
  const ranked = candidates
    .map((candidate) => {
      const score01 = keys.reduce((sum, key) => {
        const criterion = candidate.criterion_scores[key] ?? 0.5
        return sum + criterion * (Math.max(0, weights[key]) / total)
      }, 0)
      return {
        ...candidate,
        score: Number((score01 * 100).toFixed(1)),
      }
    })
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))

  return { ranked_candidates: ranked, warnings: [] }
}

export const guestStore: BriefReadyApi = {
  async listProjectVersions(): Promise<ProjectVersionHistory> { return { items: [], next_before_version: null } },
  async getProjectVersion(): Promise<ProjectVersionDetail> { throw new Error('Project snapshots are unavailable in guest preview mode.') },
  async compareProjectVersions(): Promise<VersionComparison> { throw new Error('Project comparisons are unavailable in guest preview mode.') },
  async listProjects() {
    const snapshot = loadSnapshot()
    return [...snapshot.projects].sort((a, b) => b.created_at.localeCompare(a.created_at))
  },

  async createProject(input) {
    const trimmed = input.name.trim()
    if (!trimmed) throw new Error('Project name is required')
    const snapshot = loadSnapshot()
    if ((input.shared_context ?? '').length > 20000) throw new Error('Project context must be at most 20,000 characters')
    const timestamp = now()
    const project: Project = {
      id: newId(),
      name: trimmed,
      description: '',
      shared_context: input.shared_context ?? '',
      client_name: input.client_name ?? null,
      project_type: input.project_type ?? 'unknown',
      deadline: input.deadline ?? null,
      context_files: input.context_files ?? [],
      created_at: timestamp,
      updated_at: timestamp,
    }
    snapshot.projects.push(project)
    snapshot.shared_context[project.id] = input.shared_context ?? ''
    snapshot.chats[project.id] = []
    saveSnapshot(snapshot)
    return project
  },
  async renameProject(projectId, name) {
    const snapshot = loadSnapshot()
    const project = requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    if (!name.trim()) throw new Error('Project name is required')
    project.name = name.trim(); project.updated_at = now(); saveSnapshot(snapshot)
    return project
  },
  async updateProject(projectId, input) {
    const snapshot = loadSnapshot()
    const project = requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    if (input.name !== undefined && !input.name.trim()) throw new Error('Project name is required')
    if (input.shared_context !== undefined && input.shared_context.length > 20000) throw new Error('Project context must be at most 20,000 characters')
    Object.assign(project, input, { updated_at: now() })
    if (input.shared_context !== undefined) snapshot.shared_context[projectId] = input.shared_context
    saveSnapshot(snapshot)
    return project
  },
  async deleteProject(projectId) {
    const snapshot = loadSnapshot()
    requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    for (const chat of snapshot.chats[projectId] ?? []) {
      for (const run of snapshot.analyses[chat.id] ?? []) delete snapshot.briefs[run.id]
      delete snapshot.analyses[chat.id]
    }
    snapshot.projects = snapshot.projects.filter((item) => item.id !== projectId)
    delete snapshot.chats[projectId]; delete snapshot.knowledge[projectId]; delete snapshot.shared_context[projectId]
    saveSnapshot(snapshot)
  },

  async getProjectContext(projectId) {
    const snapshot = loadSnapshot()
    requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    return {
      project_id: projectId,
      shared_context: snapshot.shared_context[projectId] ?? '',
    }
  },

  async saveProjectContext(projectId, sharedContext) {
    const snapshot = loadSnapshot()
    const project = requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    if (sharedContext.length > 20000) {
      throw new Error('Project context must be at most 20,000 characters')
    }
    snapshot.shared_context[projectId] = sharedContext
    project.shared_context = sharedContext
    project.updated_at = now()
    if (projectId !== 'standalone') snapshot.knowledge[projectId] = computeKnowledge(snapshot, projectId)
    saveSnapshot(snapshot)
    return { project_id: projectId, shared_context: sharedContext }
  },

  async getProjectKnowledge(projectId) {
    const snapshot = loadSnapshot()
    requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    return computeKnowledge(snapshot, projectId)
  },

  async listChats(projectId) {
    const snapshot = loadSnapshot()
    if (projectId !== 'standalone') requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    return [...(snapshot.chats[projectId] ?? [])].sort((a, b) => b.created_at.localeCompare(a.created_at))
  },

  async listAllChats() {
    return Object.values(loadSnapshot().chats).flat().sort((a, b) => b.updated_at.localeCompare(a.updated_at))
  },

  async createChat(projectId, title) {
    const trimmed = title.trim()
    if (!trimmed) throw new Error('Chat title is required')
    const snapshot = loadSnapshot()
    if (projectId !== 'standalone') requireItem(snapshot.projects.find((item) => item.id === projectId), 'Project')
    const timestamp = now()
    const chat: Chat = {
      id: newId(),
      project_id: projectId === 'standalone' ? null : projectId,
      title: trimmed,
      created_at: timestamp,
      updated_at: timestamp,
    }
    snapshot.chats[projectId] = [...(snapshot.chats[projectId] ?? []), chat]
    snapshot.analyses[chat.id] = []
    saveSnapshot(snapshot)
    return chat
  },
  async renameChat(projectId, chatId, title) {
    const snapshot = loadSnapshot()
    const chat = requireItem((snapshot.chats[projectId] ?? []).find((item) => item.id === chatId), 'Chat')
    if (!title.trim()) throw new Error('Chat title is required')
    chat.title = title.trim(); chat.updated_at = now(); saveSnapshot(snapshot)
    return chat
  },
  async deleteChat(projectId, chatId) {
    const snapshot = loadSnapshot()
    requireItem((snapshot.chats[projectId] ?? []).find((item) => item.id === chatId), 'Chat')
    for (const run of snapshot.analyses[chatId] ?? []) delete snapshot.briefs[run.id]
    snapshot.chats[projectId] = (snapshot.chats[projectId] ?? []).filter((item) => item.id !== chatId)
    delete snapshot.analyses[chatId]
    if (projectId !== 'standalone') snapshot.knowledge[projectId] = computeKnowledge(snapshot, projectId)
    saveSnapshot(snapshot)
  },

  async listAnalyses(projectId, chatId) {
    const snapshot = loadSnapshot()
    const chats = snapshot.chats[projectId] ?? []
    requireItem(chats.find((item) => item.id === chatId), 'Chat')
    const runs = snapshot.analyses[chatId] ?? []
    return [...runs]
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
      .map((run): AnalysisRunSummary => ({
        id: run.id,
        chat_id: chatId,
        source_message_id: run.source_message_id,
        created_at: run.created_at,
        input_preview: run.response.input.text.slice(0, 160),
      }))
  },

  async createAnalysis(projectId, chatId, input, onProgress) {
    if (!input.text.trim()) throw new Error('Client request is required')
    const snapshotBefore = loadSnapshot()
    const chatsBefore = snapshotBefore.chats[projectId] ?? []
    requireItem(chatsBefore.find((item) => item.id === chatId), 'Chat')

    const runId = newId()
    const project = snapshotBefore.projects.find((item) => item.id === projectId)
    const projectContext = project ? JSON.stringify({
      shared_context: snapshotBefore.shared_context[projectId] ?? project.shared_context ?? '',
      client_name: project.client_name,
      project_type: project.project_type,
      deadline: project.deadline,
    }) : ''
    let analysisResponse = await runStatelessAnalysis(input, runId, projectContext, onProgress)

    // Reload snapshot after async analysis in case another local tab wrote meanwhile.
    const snapshot = loadSnapshot()
    const chats = snapshot.chats[projectId] ?? []
    const chat = requireItem(chats.find((item) => item.id === chatId), 'Chat')
    const priorKnowledge = computeKnowledge(snapshot, projectId, projectId === 'standalone' ? chatId : undefined)
    if (priorKnowledge.confirmed_requirements.length > 0) {
      analysisResponse = mergeCarriedKnowledge(analysisResponse, priorKnowledge)
    }

    const timestamp = now()
    if (chat.title === 'New chat' && (snapshot.analyses[chatId] ?? []).length === 0) chat.title = analysisResponse.chat_title
    const run: GuestAnalysisRun = {
      id: runId,
      chat_id: chatId,
      source_message_id: newId(),
      created_at: timestamp,
      response: analysisResponse,
    }
    snapshot.analyses[chatId] = [...(snapshot.analyses[chatId] ?? []), run]
    snapshot.briefs[runId] = [
      {
        id: newId(),
        analysis_run_id: runId,
        version: 1,
        content: analysisResponse.brief_markdown,
        created_at: timestamp,
      },
    ]
    chat.updated_at = timestamp
    if (projectId !== 'standalone') snapshot.knowledge[projectId] = computeKnowledge(snapshot, projectId)
    saveSnapshot(snapshot, runId)
    return run
  },

  async getAnalysis(projectId, chatId, runId) {
    const snapshot = loadSnapshot()
    const chats = snapshot.chats[projectId] ?? []
    requireItem(chats.find((item) => item.id === chatId), 'Chat')
    const runs = snapshot.analyses[chatId] ?? []
    return requireItem(runs.find((item) => item.id === runId), 'Analysis')
  },

  async quickAnalysis({ project_id, chat_id, input, request_token }, onProgress): Promise<QuickAnalysisResult> {
    if (!input.text.trim()) throw new Error('Client request is required')

    const tokens = loadQuickTokens()
    const existing = tokens.find((t) => t.token === request_token)
    if (existing) {
      const snap = loadSnapshot()
      const chats = snap.chats[existing.project_id ?? 'standalone'] ?? []
      const chat = chats.find((c) => c.id === existing.chat_id)
      const runs = chat ? snap.analyses[chat.id] ?? [] : []
      const run = runs.find((r) => r.id === existing.run_id)
      if (run) {
        return {
          project_id: existing.project_id,
          chat_id: existing.chat_id,
          created_project: false,
          created_chat: false,
          run,
        }
      }
    }

    const projectId = project_id ?? 'standalone'
    if (projectId !== 'standalone') {
      const snap = loadSnapshot()
      requireItem(snap.projects.find((p) => p.id === projectId), 'Project')
    }

    let createdChat = false
    let chatId = chat_id ?? null
    if (!chatId) {
      const chat = await this.createChat(projectId, deriveChatTitle(input.text))
      chatId = chat.id
      createdChat = true
    }

    const run = await this.createAnalysis(projectId, chatId, input, onProgress)
    if (createdChat && run.response.chat_title?.trim()) {
      const snapshot = loadSnapshot()
      const chat = (snapshot.chats[projectId] ?? []).find((item) => item.id === chatId)
      if (chat) {
        chat.title = run.response.chat_title
        chat.updated_at = now()
        saveSnapshot(snapshot)
      }
    }

    const fresh = loadQuickTokens()
    const stale = Date.now() - QUICK_TOKEN_TTL_MS
    const pruned = fresh.filter((t) => new Date(t.created_at).getTime() >= stale && t.token !== request_token)
    pruned.push({ token: request_token, project_id: project_id ?? null, chat_id: chatId, run_id: run.id, created_at: now() })
    saveQuickTokens(pruned)

    return { project_id: project_id ?? null, chat_id: chatId, created_project: false, created_chat: createdChat, run }
  },

  async listBriefVersions(projectId, chatId, runId) {
    await this.getAnalysis(projectId, chatId, runId)
    const snapshot = loadSnapshot()
    return [...(snapshot.briefs[runId] ?? [])].sort((a, b) => b.version - a.version)
  },

  async saveBriefVersion(projectId, chatId, runId, content, baseVersion) {
    await this.getAnalysis(projectId, chatId, runId)
    if (!content.trim()) throw new Error('Brief cannot be blank')
    const snapshot = loadSnapshot()
    const existing = snapshot.briefs[runId] ?? []
    const latest = existing.length > 0 ? Math.max(...existing.map((item) => item.version)) : 0
    if (baseVersion !== latest) {
      throw new Error('Brief has a newer version; reload before saving')
    }
    const version: BriefVersion = {
      id: newId(),
      analysis_run_id: runId,
      version: latest + 1,
      content,
      created_at: now(),
    }
    snapshot.briefs[runId] = [...existing, version]
    snapshot.knowledge[projectId] = computeKnowledge(snapshot, projectId)
    saveSnapshot(snapshot, runId)
    return version
  },

  async rerankClarifications(projectId, chatId, runId, weights) {
    const run = await this.getAnalysis(projectId, chatId, runId)
    return rankQuestionsLocally(run.response.questions, run.response.requirements, weights)
  },

  async buildClarificationMessage(questions) {
    if (questions.length === 0) {
      return 'No clarification questions. The brief covers everything that was asked.'
    }
    const lines = [
      'Hi,',
      '',
      'To finalise the brief we need a few clarifications. Where possible, please reply in the suggested format next to each question.',
      '',
    ]
    questions.forEach((question, index) => {
      lines.push(`${index + 1}. ${question.question}${question.blocking ? ' (blocks implementation)' : ''}`)
      if (question.reason) lines.push(`   Why we ask: ${question.reason}`)
      if (question.suggested_format) lines.push(`   Suggested format: ${question.suggested_format}`)
    })
    return [...lines, '', 'Thanks.'].join('\n') + '\n'
  },

  async getActionBrief(projectId, chatId, runId) {
    const run = await this.getAnalysis(projectId, chatId, runId)
    return buildActionBriefLocally(
      run.response.tasks,
      run.response.requirements,
      run.response.questions,
    )
  },

  async rerankTechnology(projectId, chatId, runId, weights) {
    const run = (await this.getAnalysis(projectId, chatId, runId)) as GuestAnalysisRun
    return rerankTechnologyLocally(run, weights)
  },

  async gmailStatus() {
    return { connected: false, email: null, scopes: [] }
  },
  async gmailConnect(): Promise<string> {
    throw new Error('Sign in to your BriefReady account to connect Gmail.')
  },
  async gmailDisconnect() {
    return { connected: false, email: null, scopes: [] }
  },
  async gmailMessages() {
    return { messages: [], next_page_token: null, result_size_estimate: 0 }
  },
  async gmailMessage(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to use Gmail.')
  },
  async gmailThread(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to use Gmail.')
  },
  async gmailImport(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to import from Gmail.')
  },
  async gmailReplyPreview(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to preview Gmail replies.')
  },
  async gmailCreateDraft(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to save Gmail drafts.')
  },
  async gmailUpdateDraft(): Promise<never> {
    throw new Error('Sign in to your BriefReady account to save Gmail drafts.')
  },
}
