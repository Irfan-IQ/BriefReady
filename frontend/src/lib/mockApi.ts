import fixture from '../../../shared/fixtures/analysis-full-pipeline.json'
import sampleRankings from '../../../shared/fixtures/clarifications-sample-presets.json'
import sampleActionBrief from '../../../shared/fixtures/action-brief-sample.json'
import sampleTechnologyRankings from '../../../shared/fixtures/technology-sample-presets.json'
import type { AnalysisResponse, AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, ClientInput, Project } from '../types/api'
import type { ActionBriefResult, ClarificationRankingResult, TechnologyRecommendationResult } from '../types/engines'
import { clarificationPresets } from './clarificationPresets'
import { technologyPresets } from './technologyPresets'
import type { BriefReadyApi } from './api'

interface MockStore {
  projects: Project[]
  chats: Chat[]
  runs: AnalysisRun[]
  versions: BriefVersion[]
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
    analysis_id: runId, analysis_status: 'degraded', warnings: ['No fixture analysis exists for this request.'], input, requirements: [],
    extractor_results: [{ extractor: 'gemini', requirements: [], warnings: ['Offline sample mode only analyzes the prefilled sample request.'] }],
    questions: [], tasks: [], stack_candidates: [],
    brief_markdown: '# Draft brief\n\nNo analysis is available for this text in offline sample mode. Connect the backend to analyze it.\n',
  }
}

export const mockApi: BriefReadyApi = {
  async listProjects() { return load().projects.slice().reverse() },
  async createProject(name) {
    const store = load()
    const project = { id: id(), name: name.trim(), description: '', created_at: now(), updated_at: now() }
    if (!project.name) throw new Error('Project name is required')
    store.projects.push(project)
    save(store)
    return project
  },
  async listChats(projectId) { return load().chats.filter((item) => item.project_id === projectId).reverse() },
  async createChat(projectId, title) {
    const store = load()
    requireItem(store.projects.find((item) => item.id === projectId), 'Project')
    if (!title.trim()) throw new Error('Chat title is required')
    const chat = { id: id(), project_id: projectId, title: title.trim(), created_at: now(), updated_at: now() }
    store.chats.push(chat)
    save(store)
    return chat
  },
  async listAnalyses(projectId, chatId) {
    const store = load()
    requireItem(store.chats.find((item) => item.id === chatId && item.project_id === projectId), 'Chat')
    return store.runs.filter((item) => item.chat_id === chatId).map((item): AnalysisRunSummary => ({
      id: item.id, chat_id: chatId, source_message_id: item.source_message_id,
      created_at: item.created_at, input_preview: item.response.input.text.slice(0, 160),
    })).reverse()
  },
  async createAnalysis(projectId, chatId, input) {
    const store = load()
    requireItem(store.chats.find((item) => item.id === chatId && item.project_id === projectId), 'Chat')
    if (!input.text.trim()) throw new Error('Client request is required')
    const runId = id()
    const run = { id: runId, chat_id: chatId, source_message_id: id(), created_at: now(), response: mockResponse(input, runId) }
    store.runs.push(run)
    store.versions.push({ id: id(), analysis_run_id: runId, version: 1, content: run.response.brief_markdown, created_at: now() })
    save(store)
    return run
  },
  async getAnalysis(projectId, chatId, runId) {
    const store = load()
    requireItem(store.chats.find((item) => item.id === chatId && item.project_id === projectId), 'Chat')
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
    if (!preset) throw new Error('Offline sample mode supports the three shown stack presets only.')
    return sampleTechnologyRankings[preset] as TechnologyRecommendationResult
  },
}
