import type { AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, ClientInput, Project } from '../types/api'
import { mockApi } from './mockApi'

export interface BriefReadyApi {
  listProjects(): Promise<Project[]>
  createProject(name: string): Promise<Project>
  listChats(projectId: string): Promise<Chat[]>
  createChat(projectId: string, title: string): Promise<Chat>
  listAnalyses(projectId: string, chatId: string): Promise<AnalysisRunSummary[]>
  createAnalysis(projectId: string, chatId: string, input: ClientInput): Promise<AnalysisRun>
  getAnalysis(projectId: string, chatId: string, runId: string): Promise<AnalysisRun>
  listBriefVersions(projectId: string, chatId: string, runId: string): Promise<BriefVersion[]>
  saveBriefVersion(projectId: string, chatId: string, runId: string, content: string, baseVersion: number): Promise<BriefVersion>
}

const baseUrl = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...init?.headers },
    })
  } catch {
    throw new Error('Cannot reach the BriefReady API. Check that the backend is running.')
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { error?: { message?: string } } | null
    throw new Error(body?.error?.message || `Request failed (${response.status})`)
  }
  return response.json() as Promise<T>
}

const path = (projectId: string, chatId: string) => `/api/v1/projects/${projectId}/chats/${chatId}`

const httpApi: BriefReadyApi = {
  listProjects: () => request('/api/v1/projects'),
  createProject: (name) => request('/api/v1/projects', { method: 'POST', body: JSON.stringify({ name }) }),
  listChats: (projectId) => request(`/api/v1/projects/${projectId}/chats`),
  createChat: (projectId, title) => request(`/api/v1/projects/${projectId}/chats`, { method: 'POST', body: JSON.stringify({ title }) }),
  listAnalyses: (projectId, chatId) => request(`${path(projectId, chatId)}/analyses`),
  createAnalysis: (projectId, chatId, input) => request(`${path(projectId, chatId)}/analyses`, { method: 'POST', body: JSON.stringify(input) }),
  getAnalysis: (projectId, chatId, runId) => request(`${path(projectId, chatId)}/analyses/${runId}`),
  listBriefVersions: (projectId, chatId, runId) => request(`${path(projectId, chatId)}/analyses/${runId}/brief-versions`),
  saveBriefVersion: (projectId, chatId, runId, content, baseVersion) => request(`${path(projectId, chatId)}/analyses/${runId}/brief-versions`, { method: 'POST', body: JSON.stringify({ content, base_version: baseVersion }) }),
}

export const isMockMode = import.meta.env.VITE_USE_MOCK_API !== 'false'
export const api: BriefReadyApi = isMockMode ? mockApi : httpApi
