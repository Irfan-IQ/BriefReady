import type { AnalysisRun, BriefVersion, Chat, Project, ProjectKnowledge } from './api'

export interface UserOut {
  id: string
  email: string
  display_name: string | null
}

export interface AuthUserResponse {
  user: UserOut
}

export interface SignupRequest {
  email: string
  password: string
  display_name?: string | null
}

export interface SignupResponse {
  user_id: string
  verification_required: true
}

export interface VerifyEmailRequest {
  token: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface PasswordResetRequest {
  email: string
}

export interface PasswordResetConfirmRequest {
  token: string
  new_password: string
}

export interface ResendVerificationRequest {
  email: string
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
  me(): Promise<AuthUserResponse>
  signup(payload: SignupRequest): Promise<SignupResponse>
  verifyEmail(payload: VerifyEmailRequest): Promise<AuthUserResponse>
  login(payload: LoginRequest): Promise<AuthUserResponse>
  logout(): Promise<void>
  requestPasswordReset(payload: PasswordResetRequest): Promise<void>
  confirmPasswordReset(payload: PasswordResetConfirmRequest): Promise<void>
  resendVerification(payload: ResendVerificationRequest): Promise<void>
  googleStartUrl(): string
  migrateGuest(snapshot: GuestSnapshot): Promise<GuestMigrateResponse>
}
