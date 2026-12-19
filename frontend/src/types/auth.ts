import type { AnalysisRun, BriefVersion, Chat, Project, ProjectKnowledge } from './api'

export interface UserOut {
  id: string
  email: string
  display_name: string | null
  last_seen_release?: string | null
  is_demo?: boolean
}

export interface AuthUserResponse {
  user: UserOut
}

export interface SignupRequest {
  email: string
  password: string
  display_name?: string | null
}

export interface LoginRequest {
  email: string
  password: string
}

export interface GuestAnalysisRun extends AnalysisRun {
  truncated?: boolean
}

export interface GuestSnapshot {
  version: 1
  migration_token: string
  projects: Project[]
  chats: Record<string, Chat[]>
  analyses: Record<string, GuestAnalysisRun[]>
  briefs: Record<string, BriefVersion[]>
  knowledge: Record<string, ProjectKnowledge>
  shared_context: Record<string, string>
}

export interface GuestMigrateResponse {
  migration_token: string
  projects: Record<string, string>
  chats: Record<string, string>
  analyses: Record<string, string>
  briefs: Record<string, string>
  knowledge: Record<string, string>
}

export interface AuthApi {
  acknowledgeRelease(releaseId: string): Promise<void>
  me(): Promise<AuthUserResponse>
  signup(payload: SignupRequest): Promise<AuthUserResponse>
  login(payload: LoginRequest): Promise<AuthUserResponse>
  demoLogin(): Promise<AuthUserResponse>
  logout(): Promise<void>
  migrateGuest(snapshot: GuestSnapshot): Promise<GuestMigrateResponse>
}
