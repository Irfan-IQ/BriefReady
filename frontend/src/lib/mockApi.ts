import fixture from '../../../shared/fixtures/analysis-full-pipeline.json'
import sampleRankings from '../../../shared/fixtures/clarifications-sample-presets.json'
import sampleActionBrief from '../../../shared/fixtures/action-brief-sample.json'
import sampleTechnologyRankings from '../../../shared/fixtures/technology-sample-presets.json'
import type { AnalysisResponse, AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, ClientInput, Project, ProjectKnowledge } from '../types/api'
import type { ActionBriefResult, ClarificationRankingResult, TechnologyRecommendationResult } from '../types/engines'
import { clarificationPresets } from './clarificationPresets'
import { technologyPresets } from './technologyPresets'
import { deriveChatTitle } from './titles'
import type { BriefReadyApi, QuickAnalysisResult } from './api'
import type { ProjectVersionDetail, ProjectVersionHistory, VersionComparison, VersionComparisonSummary, VersionGraphEdge, VersionRequirementChange, SnapshotRequirement } from '../types/projectVersions'

interface MockQuickToken {
  token: string
  project_id: string | null
  chat_id: string
  run_id: string
  created_at: string
}

interface MockStore {
  projects: Project[]
  chats: Chat[]
  runs: AnalysisRun[]
  versions: BriefVersion[]
  contexts?: Record<string, string>
  quickTokens?: MockQuickToken[]
}

const key = 'briefready.mock.v1'
const empty = (): MockStore => ({ projects: [], chats: [], runs: [], versions: [] })
const now = () => new Date().toISOString()
const id = () => crypto.randomUUID()

function load(): MockStore {
  try {
    return JSON.parse(localStorage.getItem(key) || '') as MockStore
  } catch {
    return empty()
  }
}

function save(store: MockStore) {
  localStorage.setItem(key, JSON.stringify(store))
}

function requireItem<T>(item: T | undefined, name: string): T {
  if (!item) throw new Error(`${name} not found`)
  return item
}

function mockResponse(input: ClientInput, runId: string): AnalysisResponse {
  if (input.text === fixture.input.text) {
    return { ...(fixture as AnalysisResponse), analysis_id: runId, input }
  }
  return {
    analysis_id: runId, chat_title: deriveChatTitle(input.text), analysis_status: 'degraded', warnings: ['No fixture analysis exists for this request.'], input, requirements: [],
    extractor_results: [{ extractor: 'gemini', requirements: [], warnings: ['Offline sample mode only analyzes the prefilled sample request.'] }],
    questions: [], tasks: [], stack_candidates: [],
    brief_markdown: '# Draft brief\n\nNo analysis is available for this text in offline sample mode. Connect the backend to analyze it.\n',
  }
}

function demoVersions(projectId: string): ProjectVersionDetail[] {
  const iso = (day: number, hour: number) => new Date(Date.UTC(2025, 11, day, hour)).toISOString()
  const req = (stable_id: string, statement: string, status = 'confirmed', conflicts_with: string[] = []): SnapshotRequirement => ({
    stable_id, statement, category: 'feature', status, lifecycle: 'active', modality: 'required', polarity: 'positive',
    verification: { state: 'supported', method: 'hybrid', issues: [] }, evidence: [{ source_id: 'client_request', quote: statement }],
    source_references: ['S001'], conflicts_with, superseded_by: null, review_reason: '', last_event: { change: 'updated', analysis_id: `demo-${projectId}` },
  })
  const snapshots: SnapshotRequirement[][] = [
    [req('budget', 'The project budget is ₹50,000.'), req('payments', 'Payments must be available only through UPI.'), req('delivery', 'Delivery is required in June.')],
    [req('budget', 'The project budget is ₹50,000.'), req('payments', 'Payments must be available only through UPI.'), req('delivery', 'Delivery is required in June.'), req('dashboard', 'An admin dashboard is required.')],
    [req('budget', 'The project budget is ₹40,000.'), req('payments', 'Payments must support UPI for all orders.'), req('delivery', 'Delivery is required in June.'), req('dashboard', 'An admin dashboard is required.')],
    [req('budget', 'The project budget is ₹40,000.'), req('payments', 'Payments must support UPI for all orders.'), req('delivery', 'Delivery is required in June.'), req('dashboard', 'An admin dashboard is required.'), req('card-payments', 'Card payments must also be supported.', 'needs_review', ['payments'])],
  ]
  return snapshots.map((requirements, index) => {
    const version_number = index + 1
    return {
      id: `mock-${projectId}-version-${version_number}`, project_id: projectId, created_by_user_id: 'mock-user', version_number,
      title: version_number === 1 ? 'Initial project scope' : `Project scope update ${version_number}`,
      description: version_number === 1 ? 'Initial snapshot' : ['Dashboard requirement added', 'Budget revised and payment wording clarified', 'Card payment requirement added'][index - 1],
      snapshot_format: 'project_requirement_ledger', schema_version: 1, content_digest: `mock-digest-${projectId}-${version_number}`,
      created_at: iso(14 + index, [10, 11, 14, 16][index]), source_metadata: { source_type: index === 0 ? 'initial_scope' : 'analysis_update' },
      snapshot: { project_id: projectId, project_type: 'software', requirements },
    }
  })
}

function compareMock(base: ProjectVersionDetail, target: ProjectVersionDetail, projectId: string): VersionComparison {
  const before = (base.snapshot.requirements ?? []) as SnapshotRequirement[]
  const after = (target.snapshot.requirements ?? []) as SnapshotRequirement[]
  const beforeMap = new Map(before.map((item) => [item.stable_id, item]))
  const afterMap = new Map(after.map((item) => [item.stable_id, item]))
  const changes: VersionRequirementChange[] = []
  for (const item of [...before, ...after.filter((item) => !beforeMap.has(item.stable_id))]) {
    const old = beforeMap.get(item.stable_id) ?? null
    const current = afterMap.get(item.stable_id) ?? null
    const change_type = !old ? 'added' : !current ? 'removed' : old.statement !== current.statement ? (item.stable_id === 'payments' ? 'clarified' : 'modified') : 'common'
    changes.push({ change_type, match_method: old && current ? 'stable_id' : 'unresolved', base: old, target: current, flags: old && current && old.statement !== current.statement ? ['statement'] : [], explanation: change_type === 'added' ? 'Requirement added in the target version.' : change_type === 'modified' ? 'Requirement wording changed.' : change_type === 'clarified' ? 'Payment requirement wording was clarified.' : change_type === 'removed' ? 'Requirement is not present in the target snapshot.' : 'Requirement is unchanged.', similarity_score: null })
  }
  const unresolved = after.filter((item) => item.conflicts_with?.length).flatMap((item) => item.conflicts_with!.map((related) => ({
    id: `mock-conflict-${item.stable_id}-${related}`, base_requirement_id: related, target_requirement_id: item.stable_id, related_requirement_id: related,
    source: 'ledger' as const, classification: 'unresolved' as const, explanation: 'The target requirement may conflict with an earlier exclusive payment requirement.', review_recommended: true,
    evidence: [...(beforeMap.get(related)?.evidence ?? []), ...(item.evidence ?? [])],
  })))
  const summary: VersionComparisonSummary = { common: 0, added: 0, removed: 0, modified: 0, clarified: 0, superseded: 0, rejected: 0, uncertain: 0, unresolved_conflicts: unresolved.length }
  changes.forEach((item) => { summary[item.change_type] += 1 })
  const nodes = changes.flatMap((item) => [item.base && { id: `${base.id}:${item.base.stable_id}`, version_id: base.id, stable_requirement_id: item.base.stable_id, label: item.base.statement, status: item.base.status, lifecycle: item.base.lifecycle, change_type: item.change_type }, item.target && { id: `${target.id}:${item.target.stable_id}`, version_id: target.id, stable_requirement_id: item.target.stable_id, label: item.target.statement, status: item.target.status, lifecycle: item.target.lifecycle, change_type: item.change_type }].filter((node) => node !== null))
  const edges: VersionGraphEdge[] = changes.filter((item) => item.base && item.target).map((item) => ({ id: `edge-${item.base!.stable_id}`, source: `${base.id}:${item.base!.stable_id}`, target: `${target.id}:${item.target!.stable_id}`, relationship: item.change_type === 'clarified' ? 'clarified' : item.change_type === 'modified' ? 'modified' : 'common', explanation: item.explanation }))
  unresolved.forEach((conflict) => edges.push({ id: conflict.id, source: `${base.id}:${conflict.related_requirement_id}`, target: `${target.id}:${conflict.target_requirement_id}`, relationship: 'contradicts', explanation: conflict.explanation }))
  return { project_id: projectId, base_version_id: base.id, target_version_id: target.id, snapshot_format: 'project_requirement_ledger', schema_version: 1, comparison_status: 'complete', semantic_status: 'available', changes, conflicts: unresolved, summary, warnings: [], graph: { nodes, edges, summary } }
}

function applyMockMetadata(project: Project, run: AnalysisRun) {
  // Offline mode has evidence only for the shared fixture. Other requests stay unclassified.
  if (run.response.input.text !== fixture.input.text) return
  project.metadata_state ??= {}
  const type = /\bwebsite\b/i.exec(run.response.input.text)
  if (type && (!project.project_type || project.project_type === 'unknown') && !project.metadata_state.project_type?.locked) {
    project.project_type = 'software'
    project.metadata_state.project_type = { source: 'inferred', quote: type[0], run_id: run.id }
  }
  const deadline = run.response.requirements.find((requirement) => requirement.category === 'deadline' && requirement.status === 'confirmed')?.evidence[0]
  if (deadline && !project.deadline && !project.metadata_state.deadline?.locked && /\b(?:build|complete|deliver|launch)\b[^.!?]*\bby\s*$/i.test(run.response.input.text.slice(0, deadline.start))) {
    const match = /^(January|February|March|April|May|June|July|August|September|October|November|December) (\d{1,2}),? (\d{4})$/i.exec(deadline.quote)
    if (match) {
      const month = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october', 'november', 'december'].indexOf(match[1].toLowerCase()) + 1
      project.deadline = `${match[3]}-${String(month).padStart(2, '0')}-${match[2].padStart(2, '0')}`
      project.metadata_state.deadline = { source: 'inferred', quote: deadline.quote, run_id: run.id }
    }
  }
}

export const mockApi: BriefReadyApi = {
  async listProjectVersions(projectId, limit = 20, beforeVersion) {
    requireItem(load().projects.find((item) => item.id === projectId), 'Project')
    const items = demoVersions(projectId).filter((item) => beforeVersion === undefined || item.version_number < beforeVersion).reverse()
    const page = items.slice(0, limit)
    return { items: page.map((item) => Object.fromEntries(Object.entries(item).filter(([key]) => key !== 'snapshot' && key !== 'source_metadata')) as unknown as ProjectVersionHistory['items'][number]), next_before_version: items.length > limit ? page[page.length - 1].version_number : null } satisfies ProjectVersionHistory
  },
  async getProjectVersion(projectId, versionId) {
    requireItem(load().projects.find((item) => item.id === projectId), 'Project')
    return requireItem(demoVersions(projectId).find((item) => item.id === versionId), 'Project version') satisfies ProjectVersionDetail
  },
  async compareProjectVersions(projectId, input) {
    requireItem(load().projects.find((item) => item.id === projectId), 'Project')
    if (input.base_version_id === input.target_version_id) throw new Error('Choose two different versions to compare.')
    const all = demoVersions(projectId)
    const base = requireItem(all.find((item) => item.id === input.base_version_id), 'Base version')
    const target = requireItem(all.find((item) => item.id === input.target_version_id), 'Target version')
    return compareMock(base, target, projectId)
  },
  async listProjects() { const store = load(); return store.projects.slice().reverse().map((project) => ({ ...project, shared_context: store.contexts?.[project.id] ?? project.shared_context ?? '' })) },
  async createProject(input) {
    const store = load()
    const project = { id: id(), name: input.name.trim(), description: '', shared_context: input.shared_context ?? '', client_name: input.client_name ?? null, project_type: input.project_type ?? 'unknown', deadline: input.deadline ?? null, context_files: input.context_files ?? [], metadata_state: {}, created_at: now(), updated_at: now() }
    if (!project.name) throw new Error('Project name is required')
    if ((input.shared_context ?? '').length > 20000) throw new Error('Project context must be at most 20,000 characters')
    store.projects.push(project)
    store.contexts ??= {}
    store.contexts[project.id] = input.shared_context ?? ''
    save(store)
    return project
  },
  async renameProject(projectId, name) {
    const store = load()
    const project = requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    if (!name.trim()) throw new Error('Project name is required')
    project.name = name.trim(); project.updated_at = now(); save(store)
    return project
  },
  async updateProject(projectId, input) {
    const store = load()
    const project = requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    if (input.name !== undefined && !input.name.trim()) throw new Error('Project name is required')
    if (input.shared_context !== undefined && input.shared_context.length > 20000) throw new Error('Project context must be at most 20,000 characters')
    const { rejected_metadata, ...fields } = input
    Object.assign(project, fields, { updated_at: now() })
    project.metadata_state ??= {}
    for (const field of ['client_name', 'project_type', 'deadline'] as const) {
      if (input[field] !== undefined || rejected_metadata?.includes(field)) project.metadata_state[field] = { source: 'manual', locked: true }
    }
    if (input.shared_context !== undefined) {
      store.contexts ??= {}
      store.contexts[projectId] = input.shared_context
    }
    save(store)
    return project
  },
  async deleteProject(projectId) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    const chatIds = new Set(store.chats.filter((item) => item.project_id === projectId).map((item) => item.id))
    const runIds = new Set(store.runs.filter((item) => chatIds.has(item.chat_id)).map((item) => item.id))
    store.projects = store.projects.filter((item) => item.id !== projectId)
    store.chats = store.chats.filter((item) => item.project_id !== projectId)
    store.runs = store.runs.filter((item) => !chatIds.has(item.chat_id))
    store.versions = store.versions.filter((item) => !runIds.has(item.analysis_run_id))
    if (store.contexts) delete store.contexts[projectId]
    save(store)
  },
  async getProjectContext(projectId) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    return { project_id: projectId, shared_context: store.contexts?.[projectId] ?? '' }
  },
  async saveProjectContext(projectId, sharedContext) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    if (sharedContext.length > 20000) throw new Error('Project context must be at most 20,000 characters')
    store.contexts ??= {}
    store.contexts[projectId] = sharedContext
    save(store)
    return { project_id: projectId, shared_context: sharedContext }
  },
  async getProjectKnowledge(projectId) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    const responses = store.runs.filter((run) => store.chats.some((chat) => chat.id === run.chat_id && chat.project_id === projectId)).map((run) => run.response)
    const latestRun = store.runs.filter((run) => store.chats.some((chat) => chat.id === run.chat_id && chat.project_id === projectId)).at(-1)
    const latestVersion = store.versions.filter((version) => version.analysis_run_id === latestRun?.id).sort((a, b) => b.version - a.version)[0]
    const confirmed = new Map<string, ProjectKnowledge['confirmed_requirements'][number]>()
    const unresolved = new Map<string, ProjectKnowledge['unresolved_requirements'][number]>()
    const questions = new Map<string, ProjectKnowledge['open_questions'][number]>()
    responses.forEach((response) => {
      response.requirements.forEach((requirement) => {
        const key = requirement.statement.toLowerCase().trim().replace(/\.$/, '')
        if (requirement.status === 'confirmed') { confirmed.set(key, requirement); unresolved.delete(key) }
        else if (!confirmed.has(key)) unresolved.set(key, requirement)
      })
      response.questions.forEach((question) => questions.set(question.question.toLowerCase().trim(), question))
    })
    return {
      project_id: projectId, shared_context: store.contexts?.[projectId] ?? '',
      confirmed_requirements: [...confirmed.values()],
      unresolved_requirements: [...unresolved.values()],
      open_questions: [...questions.values()],
      latest_brief_markdown: latestVersion?.content ?? '',
    } satisfies ProjectKnowledge
  },
  async listChats(projectId) { return load().chats.filter((item) => item.project_id === projectId).reverse() },
  async listAllChats() { return load().chats.slice().sort((a, b) => b.updated_at.localeCompare(a.updated_at)) },
  async createChat(projectId, title) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    if (!title.trim()) throw new Error('Chat title is required')
    const chat = { id: id(), project_id: projectId, title: title.trim(), created_at: now(), updated_at: now() }
    store.chats.push(chat)
    save(store)
    return chat
  },
  async renameChat(projectId, chatId, title) {
    const store = load()
    const chat = requireItem(store.chats.find((item) => item.project_id === (projectId === 'standalone' ? null : projectId) && item.id === chatId), 'Chat')
    if (!title.trim()) throw new Error('Chat title is required')
    chat.title = title.trim(); chat.updated_at = now(); save(store)
    return chat
  },
  async deleteChat(projectId, chatId) {
    const store = load()
    requireItem(store.chats.find((item) => item.project_id === (projectId === 'standalone' ? null : projectId) && item.id === chatId), 'Chat')
    const runIds = new Set(store.runs.filter((item) => item.chat_id === chatId).map((item) => item.id))
    store.chats = store.chats.filter((item) => item.id !== chatId)
    store.runs = store.runs.filter((item) => item.chat_id !== chatId)
    store.versions = store.versions.filter((item) => !runIds.has(item.analysis_run_id))
    save(store)
  },
  async listAnalyses(projectId, chatId) {
    const store = load()
    requireItem(store.chats.find((item) => item.id === chatId && item.project_id === (projectId === 'standalone' ? null : projectId)), 'Chat')
    return store.runs.filter((item) => item.chat_id === chatId).map((item): AnalysisRunSummary => ({
      id: item.id, chat_id: chatId, source_message_id: item.source_message_id,
      created_at: item.created_at, input_preview: item.response.input.text.slice(0, 160),
    })).reverse()
  },
  async createAnalysis(projectId, chatId, input) {
    const store = load()
    const chat = requireItem(store.chats.find((item) => item.id === chatId && item.project_id === (projectId === 'standalone' ? null : projectId)), 'Chat')
    if (!input.text.trim()) throw new Error('Client request is required')
    const runId = id()
    const run = { id: runId, chat_id: chatId, source_message_id: id(), created_at: now(), response: mockResponse(input, runId) }
    const project = store.projects.find((item) => item.id === projectId)
    if (project) applyMockMetadata(project, run)
    if (chat.title === 'New chat' && !store.runs.some((item) => item.chat_id === chatId)) chat.title = run.response.chat_title
    store.runs.push(run)
    store.versions.push({ id: id(), analysis_run_id: runId, version: 1, content: run.response.brief_markdown, created_at: now() })
    save(store)
    return run
  },
  async quickAnalysis({ project_id, chat_id, input, request_token }): Promise<QuickAnalysisResult> {
    if (!input.text.trim()) throw new Error('Client request is required')
    const store = load()
    store.quickTokens ??= []
    const existing = store.quickTokens.find((t) => t.token === request_token)
    if (existing) {
      const run = store.runs.find((r) => r.id === existing.run_id)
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

    const project = project_id ? store.projects.find((p) => p.id === project_id) : undefined
    if (project_id && !project) throw new Error('This project is no longer available. Choose another project or remove the selection.')

    let createdChat = false
    let chat = chat_id ? store.chats.find((c) => c.id === chat_id && c.project_id === (project?.id ?? null)) : undefined
    if (!chat) {
      chat = { id: id(), project_id: project?.id ?? null, title: deriveChatTitle(input.text), created_at: now(), updated_at: now() }
      store.chats.push(chat)
      createdChat = true
    }

    const runId = id()
    const run: AnalysisRun = { id: runId, chat_id: chat.id, source_message_id: id(), created_at: now(), response: mockResponse(input, runId) }
    if (project) applyMockMetadata(project, run)
    if (createdChat) chat.title = run.response.chat_title
    store.runs.push(run)
    store.versions.push({ id: id(), analysis_run_id: runId, version: 1, content: run.response.brief_markdown, created_at: now() })
    store.quickTokens.push({ token: request_token, project_id: project?.id ?? null, chat_id: chat.id, run_id: run.id, created_at: now() })

    const stale = Date.now() - 24 * 60 * 60 * 1000
    store.quickTokens = store.quickTokens.filter((t) => new Date(t.created_at).getTime() >= stale)

    save(store)
    return { project_id: project?.id ?? null, chat_id: chat.id, created_project: false, created_chat: createdChat, run }
  },
  async getAnalysis(projectId, chatId, runId) {
    const store = load()
    requireItem(store.chats.find((item) => item.id === chatId && item.project_id === (projectId === 'standalone' ? null : projectId)), 'Chat')
    return requireItem(store.runs.find((item) => item.id === runId && item.chat_id === chatId), 'Analysis')
  },
  async listBriefVersions(projectId, chatId, runId) {
    await this.getAnalysis(projectId, chatId, runId)
    return load().versions.filter((item) => item.analysis_run_id === runId).sort((a, b) => b.version - a.version)
  },
  async saveBriefVersion(projectId, chatId, runId, content, baseVersion) {
    await this.getAnalysis(projectId, chatId, runId)
    if (!content.trim()) throw new Error('Brief cannot be blank')
    const store = load()
    const latest = Math.max(...store.versions.filter((item) => item.analysis_run_id === runId).map((item) => item.version))
    if (baseVersion !== latest) throw new Error('Brief has a newer version; reload before saving')
    const version = { id: id(), analysis_run_id: runId, version: latest + 1, content, created_at: now() }
    store.versions.push(version)
    save(store)
    return version
  },
  async rerankClarifications(projectId, chatId, runId, weights) {
    const run = await this.getAnalysis(projectId, chatId, runId)
    if (run.response.input.text !== fixture.input.text) return { ranked: [], warnings: ['No sample ranking exists for this request.'] }
    const preset = (Object.keys(clarificationPresets) as (keyof typeof clarificationPresets)[]).find((name) =>
      Object.entries(clarificationPresets[name]).every(([criterion, value]) => weights[criterion as keyof typeof weights] === value),
    )
    if (!preset) throw new Error('Offline sample mode supports the three shown ranking presets only.')
    return sampleRankings[preset] as ClarificationRankingResult
  },
  async buildClarificationMessage(questions) {
    if (questions.length === 0) return 'No clarification questions. The brief covers everything that was asked.'
    const lines = ['Hi,', '', 'To finalise the brief we need a few clarifications. Where possible, please reply in the suggested format next to each question.', '']
    questions.forEach((question, index) => {
      lines.push(`${index + 1}. ${question.question}${question.blocking ? ' (blocks implementation)' : ''}`)
      if (question.reason) lines.push(`   Why we ask: ${question.reason}`)
      if (question.suggested_format) lines.push(`   Suggested format: ${question.suggested_format}`)
    })
    return [...lines, '', 'Thanks.'].join('\n') + '\n'
  },
  async getActionBrief(projectId, chatId, runId) {
    const run = await this.getAnalysis(projectId, chatId, runId)
    if (run.response.input.text === fixture.input.text) return sampleActionBrief as ActionBriefResult
    return { tasks: [], ordered_tasks: [], nodes: [], edges: [], dependency_levels: [], parallel_groups: [], blocked_tasks: [], cycle_task_ids: [], validation_errors: [] }
  },
  async rerankTechnology(projectId, chatId, runId, weights) {
    const run = await this.getAnalysis(projectId, chatId, runId)
    if (run.response.input.text !== fixture.input.text || run.response.input.project_type !== 'software') return { ranked_candidates: [], warnings: [] }
    const preset = (Object.keys(technologyPresets) as (keyof typeof technologyPresets)[]).find((name) =>
      Object.entries(technologyPresets[name]).every(([criterion, value]) => weights[criterion as keyof typeof weights] === value),
    )
    if (!preset) throw new Error('Offline sample mode supports the shown stack presets only.')
    if (preset === 'budget') {
      return {
        ranked_candidates: [...run.response.stack_candidates].sort((a, b) =>
          Object.entries(weights).reduce((sum, [key, weight]) => sum + (b.criterion_scores[key] ?? 0) * weight, 0)
          - Object.entries(weights).reduce((sum, [key, weight]) => sum + (a.criterion_scores[key] ?? 0) * weight, 0),
        ),
        warnings: [],
      }
    }
    return sampleTechnologyRankings[preset] as TechnologyRecommendationResult
  },
  async gmailStatus() { return { connected: false, email: null, scopes: [] } },
  async gmailConnect(): Promise<string> { throw new Error('Gmail requires the backend API. Turn off offline sample mode to connect.') },
  async gmailDisconnect() { return { connected: false, email: null, scopes: [] } },
  async gmailMessages() { return { messages: [], next_page_token: null, result_size_estimate: 0 } },
  async gmailMessage(): Promise<never> { throw new Error('Gmail requires the backend API.') },
  async gmailThread(): Promise<never> { throw new Error('Gmail requires the backend API.') },
  async gmailImport(): Promise<never> { throw new Error('Gmail requires the backend API.') },
  async gmailReplyPreview(): Promise<never> { throw new Error('Gmail requires the backend API.') },
  async gmailCreateDraft(): Promise<never> { throw new Error('Gmail requires the backend API.') },
  async gmailUpdateDraft(): Promise<never> { throw new Error('Gmail requires the backend API.') },
}
