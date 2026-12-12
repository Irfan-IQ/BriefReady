/* eslint-disable react-refresh/only-export-components */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { UserOut } from '../types/auth'
import { ApiHttpError, authApi, createHttpApi, isMockMode, type BriefReadyApi } from './api'
import { guestStore } from './guestStore'
import { mockApi } from './mockApi'

export type AuthState =
  | { kind: 'loading' }
  | { kind: 'guest' }
  | { kind: 'user'; user: UserOut }

type SettledAuthState = Exclude<AuthState, { kind: 'loading' }>

export interface AuthContext {
  state: AuthState
  signup: (email: string, password: string, displayName?: string) => Promise<{ verification_required: true }>
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  requestPasswordReset: (email: string) => Promise<void>
  confirmPasswordReset: (token: string, newPassword: string) => Promise<void>
  resendVerification: (email: string) => Promise<void>
  loginWithGoogle: () => void
  verifyEmail: (token: string) => Promise<void>
}

const AuthReactContext = createContext<AuthContext | null>(null)
const ApiAdapterReactContext = createContext<BriefReadyApi | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() =>
    isMockMode ? { kind: 'guest' } : { kind: 'loading' },
  )
  const stateRef = useRef<AuthState>(state)
  const waitersRef = useRef<((settled: SettledAuthState) => void)[]>([])

  const applyState = useCallback((next: SettledAuthState) => {
    stateRef.current = next
    setState(next)
    if (waitersRef.current.length > 0) {
      const pending = waitersRef.current.splice(0)
      for (const resolve of pending) {
        resolve(next)
      }
    }
  }, [])

  useEffect(() => {
    stateRef.current = state
    if (state.kind !== 'loading' && waitersRef.current.length > 0) {
      const pending = waitersRef.current.splice(0)
      for (const resolve of pending) {
        resolve(state)
      }
    }
  }, [state])

  useEffect(() => {
    if (isMockMode) return
    let active = true
    authApi
      .me()
      .then((res) => {
        if (active) applyState({ kind: 'user', user: res.user })
      })
      .catch((err: unknown) => {
        if (!active) return
        if (err instanceof ApiHttpError && err.status === 401) {
          applyState({ kind: 'guest' })
        } else {
          // Cold visit without configured auth or unreachable backend still degrades cleanly to guest mode.
          applyState({ kind: 'guest' })
        }
      })
    return () => {
      active = false
    }
  }, [applyState])

  const softDowngradeToGuest = useCallback(() => {
    setState((prev) => (prev.kind === 'guest' ? prev : { kind: 'guest' }))
  }, [])

  const userHttpApi = useMemo(
    () => createHttpApi(softDowngradeToGuest),
    [softDowngradeToGuest],
  )

  const resolveAdapter = useCallback(async (): Promise<BriefReadyApi> => {
    if (isMockMode) return mockApi
    const current = stateRef.current
    if (current.kind === 'user') return userHttpApi
    if (current.kind === 'guest') return guestStore
    const settled = await new Promise<SettledAuthState>((resolve) => {
      waitersRef.current.push(resolve)
    })
    return settled.kind === 'user' ? userHttpApi : guestStore
  }, [userHttpApi])

  const dynamicApi = useMemo<BriefReadyApi>(() => {
    if (isMockMode) return mockApi
    return {
      listProjects: async () => (await resolveAdapter()).listProjects(),
      createProject: async (name) => (await resolveAdapter()).createProject(name),
      getProjectContext: async (projectId) => (await resolveAdapter()).getProjectContext(projectId),
      saveProjectContext: async (projectId, sharedContext) => (await resolveAdapter()).saveProjectContext(projectId, sharedContext),
      getProjectKnowledge: async (projectId) => (await resolveAdapter()).getProjectKnowledge(projectId),
      listChats: async (projectId) => (await resolveAdapter()).listChats(projectId),
      createChat: async (projectId, title) => (await resolveAdapter()).createChat(projectId, title),
      listAnalyses: async (projectId, chatId) => (await resolveAdapter()).listAnalyses(projectId, chatId),
      createAnalysis: async (projectId, chatId, input) => (await resolveAdapter()).createAnalysis(projectId, chatId, input),
      getAnalysis: async (projectId, chatId, runId) => (await resolveAdapter()).getAnalysis(projectId, chatId, runId),
      listBriefVersions: async (projectId, chatId, runId) => (await resolveAdapter()).listBriefVersions(projectId, chatId, runId),
      saveBriefVersion: async (projectId, chatId, runId, content, baseVersion) =>
        (await resolveAdapter()).saveBriefVersion(projectId, chatId, runId, content, baseVersion),
      rerankClarifications: async (projectId, chatId, runId, weights) =>
        (await resolveAdapter()).rerankClarifications(projectId, chatId, runId, weights),
      buildClarificationMessage: async (questions) =>
        (await resolveAdapter()).buildClarificationMessage(questions),
      getActionBrief: async (projectId, chatId, runId) =>
        (await resolveAdapter()).getActionBrief(projectId, chatId, runId),
      rerankTechnology: async (projectId, chatId, runId, weights) =>
        (await resolveAdapter()).rerankTechnology(projectId, chatId, runId, weights),
      gmailStatus: async () => (await resolveAdapter()).gmailStatus(),
      gmailConnect: async () => (await resolveAdapter()).gmailConnect(),
      gmailDisconnect: async () => (await resolveAdapter()).gmailDisconnect(),
      gmailMessages: async (query, pageToken) => (await resolveAdapter()).gmailMessages(query, pageToken),
      gmailMessage: async (id) => (await resolveAdapter()).gmailMessage(id),
      gmailThread: async (id) => (await resolveAdapter()).gmailThread(id),
      gmailImport: async (input) => (await resolveAdapter()).gmailImport(input),
      gmailReplyPreview: async (projectId, chatId, analysisId) =>
        (await resolveAdapter()).gmailReplyPreview(projectId, chatId, analysisId),
      gmailCreateDraft: async (preview, idempotencyKey) =>
        (await resolveAdapter()).gmailCreateDraft(preview, idempotencyKey),
      gmailUpdateDraft: async (draftId, preview) =>
        (await resolveAdapter()).gmailUpdateDraft(draftId, preview),
    }
  }, [resolveAdapter])

  const signup = useCallback(async (email: string, password: string, displayName?: string) => {
    const res = await authApi.signup({
      email,
      password,
      display_name: displayName?.trim() ? displayName.trim() : null,
    })
    return { verification_required: res.verification_required }
  }, [])

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await authApi.login({ email, password })
      applyState({ kind: 'user', user: res.user })
    },
    [applyState],
  )

  const verifyEmail = useCallback(
    async (token: string) => {
      const res = await authApi.verifyEmail({ token })
      applyState({ kind: 'user', user: res.user })
    },
    [applyState],
  )

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } finally {
      applyState({ kind: 'guest' })
    }
  }, [applyState])

  const requestPasswordReset = useCallback(async (email: string) => {
    await authApi.requestPasswordReset({ email })
  }, [])

  const confirmPasswordReset = useCallback(async (token: string, newPassword: string) => {
    await authApi.confirmPasswordReset({ token, new_password: newPassword })
  }, [])

  const resendVerification = useCallback(async (email: string) => {
    await authApi.resendVerification({ email })
  }, [])

  const loginWithGoogle = useCallback(() => {
    window.location.assign(authApi.googleStartUrl())
  }, [])

  const value = useMemo<AuthContext>(
    () => ({
      state,
      signup,
      login,
      logout,
      requestPasswordReset,
      confirmPasswordReset,
      resendVerification,
      loginWithGoogle,
      verifyEmail,
    }),
    [
      state,
      signup,
      login,
      logout,
      requestPasswordReset,
      confirmPasswordReset,
      resendVerification,
      loginWithGoogle,
      verifyEmail,
    ],
  )

  return (
    <AuthReactContext.Provider value={value}>
      <ApiAdapterReactContext.Provider value={dynamicApi}>
        {children}
      </ApiAdapterReactContext.Provider>
    </AuthReactContext.Provider>
  )
}

export function useAuth(): AuthContext {
  const ctx = useContext(AuthReactContext)
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider')
  }
  return ctx
}

export function useApi(): BriefReadyApi {
  const adapter = useContext(ApiAdapterReactContext)
  if (!adapter) {
    throw new Error('useApi must be used within an AuthProvider')
  }
  return adapter
}
