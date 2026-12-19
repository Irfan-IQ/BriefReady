import type { AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, ClientInput, ClarificationQuestion, Project, ProjectContext, ProjectCreate, ProjectKnowledge, ProjectRequirementLedger, ProjectUpdate } from '../types/api'
import type { AuthApi } from '../types/auth'
import type { GmailConnectionStatus, GmailEmailDetail, GmailEmailPage, GmailImportRequest, GmailImportResponse, GmailReplyPreview, GmailDraftResponse, GmailThreadDetail } from '../types/gmail'
import type { ActionBriefResult, ClarificationRankingResult, ClarificationWeights, TechnologyRecommendationResult, TechnologyWeights } from '../types/engines'
import type { CompareVersionsRequest, ProjectVersionDetail, ProjectVersionHistory, VersionComparison } from '../types/projectVersions'
import { mockApi } from './mockApi'

export interface QuickAnalysisResult {
  project_id: string | null
  chat_id: string
  created_project: boolean
  created_chat: boolean
  run: AnalysisRun
}

export interface BriefReadyApi {
  listProjects(): Promise<Project[]>
  createProject(input: ProjectCreate): Promise<Project>
  renameProject(projectId: string, name: string): Promise<Project>
  updateProject(projectId: string, input: ProjectUpdate): Promise<Project>
  deleteProject(projectId: string): Promise<void>
  quickAnalysis(input: {
    project_id?: string | null
    chat_id?: string | null
    input: ClientInput
    request_token: string
  }, onProgress?: (stage: string) => void): Promise<QuickAnalysisResult>
  getProjectContext(projectId: string): Promise<ProjectContext>
  saveProjectContext(projectId: string, sharedContext: string): Promise<ProjectContext>
  getProjectKnowledge(projectId: string): Promise<ProjectKnowledge>
  getProjectRequirementLedger?(projectId: string): Promise<ProjectRequirementLedger>
  listProjectVersions(projectId: string, limit?: number, beforeVersion?: number): Promise<ProjectVersionHistory>
  getProjectVersion(projectId: string, versionId: string): Promise<ProjectVersionDetail>
  compareProjectVersions(projectId: string, input: CompareVersionsRequest): Promise<VersionComparison>
  resolveProjectRequirement?(projectId: string, stableId: string, decision: 'accept' | 'reject', expectedHistoryLength: number): Promise<ProjectRequirementLedger>
  listChats(projectId: string): Promise<Chat[]>
  listAllChats(): Promise<Chat[]>
  createChat(projectId: string, title: string): Promise<Chat>
  renameChat(projectId: string, chatId: string, title: string): Promise<Chat>
  deleteChat(projectId: string, chatId: string): Promise<void>
  listAnalyses(projectId: string, chatId: string): Promise<AnalysisRunSummary[]>
  createAnalysis(projectId: string, chatId: string, input: ClientInput, onProgress?: (stage: string) => void): Promise<AnalysisRun>
  getAnalysis(projectId: string, chatId: string, runId: string): Promise<AnalysisRun>
  listBriefVersions(projectId: string, chatId: string, runId: string): Promise<BriefVersion[]>
  saveBriefVersion(projectId: string, chatId: string, runId: string, content: string, baseVersion: number): Promise<BriefVersion>
  rerankClarifications(projectId: string, chatId: string, runId: string, weights: ClarificationWeights): Promise<ClarificationRankingResult>
  buildClarificationMessage(questions: ClarificationQuestion[]): Promise<string>
  getActionBrief(projectId: string, chatId: string, runId: string): Promise<ActionBriefResult>
  rerankTechnology(projectId: string, chatId: string, runId: string, weights: TechnologyWeights): Promise<TechnologyRecommendationResult>
  gmailStatus(): Promise<GmailConnectionStatus>
  gmailConnect(): Promise<string>
  gmailDisconnect(): Promise<GmailConnectionStatus>
  gmailMessages(query: string, pageToken?: string): Promise<GmailEmailPage>
  gmailMessage(id: string): Promise<GmailEmailDetail>
  gmailThread(id: string): Promise<GmailThreadDetail>
  gmailImport(input: GmailImportRequest): Promise<GmailImportResponse>
  gmailReplyPreview(projectId: string, chatId: string, analysisId: string): Promise<GmailReplyPreview>
  gmailCreateDraft(preview: GmailReplyPreview, idempotencyKey: string): Promise<GmailDraftResponse>
  gmailUpdateDraft(draftId: string, preview: GmailReplyPreview): Promise<GmailDraftResponse>
}

export class ApiHttpError extends Error {
  readonly status: number
  readonly code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.name = 'ApiHttpError'
    this.status = status
    this.code = code
  }
}

const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

async function rawRequest<T>(
  routePath: string,
  init?: RequestInit,
  onUnauthorized?: () => void,
): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${routePath}`, {
      ...init,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch {
    throw new Error('Cannot reach the BriefReady API. Check that the backend is running.')
  }
  if (!response.ok) {
    if (response.status === 401 && onUnauthorized) {
      onUnauthorized()
    }
    const body = (await response.json().catch(() => null)) as {
      error?: { code?: string; message?: string }
    } | null
    throw new ApiHttpError(
      body?.error?.message || `Request failed (${response.status})`,
      response.status,
      body?.error?.code,
    )
  }
  if (response.status === 204) {
    return undefined as T
  }
  return response.json() as Promise<T>
}

const chatPath = (projectId: string, chatId: string) => `/api/v1/projects/${projectId}/chats/${chatId}`

export function createHttpApi(onUnauthorized?: () => void): BriefReadyApi {
  const request = <T>(routePath: string, init?: RequestInit) =>
    rawRequest<T>(routePath, init, onUnauthorized)

  return {
    listProjects: () => request('/api/v1/projects'),
    createProject: (input) => request('/api/v1/projects', { method: 'POST', body: JSON.stringify(input) }),
    renameProject: (projectId, name) => request(`/api/v1/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
    updateProject: (projectId, input) => request(`/api/v1/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify(input) }),
    deleteProject: (projectId) => request(`/api/v1/projects/${projectId}`, { method: 'DELETE' }),
    quickAnalysis: (body) => request('/api/v1/analyses/quick', { method: 'POST', body: JSON.stringify(body) }),
    getProjectContext: (projectId) => request(`/api/v1/projects/${projectId}/context`),
    saveProjectContext: (projectId, shared_context) => request(`/api/v1/projects/${projectId}/context`, { method: 'PUT', body: JSON.stringify({ shared_context }) }),
    getProjectKnowledge: (projectId) => request(`/api/v1/projects/${projectId}/knowledge`),
    getProjectRequirementLedger: (projectId) => request(`/api/v1/projects/${projectId}/requirement-ledger`),
    listProjectVersions: (projectId, limit = 20, beforeVersion) => request(`/api/v1/projects/${projectId}/versions?${new URLSearchParams({ limit: String(limit), ...(beforeVersion ? { before_version: String(beforeVersion) } : {}) })}`),
    getProjectVersion: (projectId, versionId) => request(`/api/v1/projects/${projectId}/versions/${encodeURIComponent(versionId)}`),
    compareProjectVersions: (projectId, input) => request(`/api/v1/projects/${projectId}/versions/compare`, { method: 'POST', body: JSON.stringify(input) }),
    resolveProjectRequirement: (projectId, stableId, decision, expected_history_length) => request(
      `/api/v1/projects/${projectId}/requirement-ledger/${stableId}/resolve`,
      { method: 'POST', body: JSON.stringify({ decision, expected_history_length }) },
    ),
    listChats: (projectId) => request(`/api/v1/projects/${projectId}/chats`),
    listAllChats: () => request('/api/v1/chats'),
    createChat: (projectId, title) => request(`/api/v1/projects/${projectId}/chats`, { method: 'POST', body: JSON.stringify({ title }) }),
    renameChat: (projectId, chatId, title) => request(chatPath(projectId, chatId), { method: 'PATCH', body: JSON.stringify({ title }) }),
    deleteChat: (projectId, chatId) => request(chatPath(projectId, chatId), { method: 'DELETE' }),
    listAnalyses: (projectId, chatId) => request(`${chatPath(projectId, chatId)}/analyses`),
    createAnalysis: (projectId, chatId, input) => request(`${chatPath(projectId, chatId)}/analyses`, { method: 'POST', body: JSON.stringify(input) }),
    getAnalysis: (projectId, chatId, runId) => request(`${chatPath(projectId, chatId)}/analyses/${runId}`),
    listBriefVersions: (projectId, chatId, runId) => request(`${chatPath(projectId, chatId)}/analyses/${runId}/brief-versions`),
    saveBriefVersion: (projectId, chatId, runId, content, baseVersion) => request(`${chatPath(projectId, chatId)}/analyses/${runId}/brief-versions`, { method: 'POST', body: JSON.stringify({ content, base_version: baseVersion }) }),
    rerankClarifications: (projectId, chatId, runId, weights) => request(`${chatPath(projectId, chatId)}/analyses/${runId}/clarifications/rank`, { method: 'POST', body: JSON.stringify({ weights }) }),
    buildClarificationMessage: async (questions) => (await request<{ message: string }>('/api/v1/clarifications/message', { method: 'POST', body: JSON.stringify({ questions }) })).message,
    getActionBrief: (projectId, chatId, runId) => request(`${chatPath(projectId, chatId)}/analyses/${runId}/action-brief`),
    rerankTechnology: (projectId, chatId, runId, weights) => request(`${chatPath(projectId, chatId)}/analyses/${runId}/technology/rank`, { method: 'POST', body: JSON.stringify({ weights }) }),
    gmailStatus: () => request('/api/v1/gmail/status'),
    gmailConnect: async () => (await request<{ authorization_url: string }>('/api/v1/gmail/connect', { method: 'POST' })).authorization_url,
    gmailDisconnect: () => request('/api/v1/gmail/disconnect', { method: 'DELETE' }),
    gmailMessages: (query, pageToken) => request(`/api/v1/gmail/messages?${new URLSearchParams({ q: query, ...(pageToken ? { page_token: pageToken } : {}) })}`),
    gmailMessage: (id) => request(`/api/v1/gmail/messages/${encodeURIComponent(id)}`),
    gmailThread: (id) => request(`/api/v1/gmail/threads/${encodeURIComponent(id)}`),
    gmailImport: (input) => request('/api/v1/gmail/imports', { method: 'POST', body: JSON.stringify(input) }),
    gmailReplyPreview: (project_id, chat_id, analysis_id) => request('/api/v1/gmail/replies/preview', { method: 'POST', body: JSON.stringify({ project_id, chat_id, analysis_id }) }),
    gmailCreateDraft: (preview, idempotency_key) => request('/api/v1/gmail/drafts', { method: 'POST', body: JSON.stringify({ ...preview, idempotency_key }) }),
    gmailUpdateDraft: (draftId, preview) => request(`/api/v1/gmail/drafts/${encodeURIComponent(draftId)}`, { method: 'PUT', body: JSON.stringify(preview) }),
  }
}

export const authApi: AuthApi = {
  acknowledgeRelease: (release_id) => rawRequest('/auth/release-acknowledgement', { method: 'POST', body: JSON.stringify({ release_id }) }),
  me: () => rawRequest('/auth/me'),
  signup: (payload) => rawRequest('/auth/signup', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload) => rawRequest('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  demoLogin: () => rawRequest('/auth/demo-login', { method: 'POST' }),
  logout: () => rawRequest('/auth/logout', { method: 'POST' }),
  migrateGuest: (snapshot) => rawRequest('/auth/migrate-guest', { method: 'POST', body: JSON.stringify(snapshot) }),
}

export const httpApi: BriefReadyApi = createHttpApi()
export const isMockMode = import.meta.env.VITE_USE_MOCK_API !== 'false'
export const api: BriefReadyApi = isMockMode ? mockApi : httpApi
