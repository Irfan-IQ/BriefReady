/* eslint-disable react-refresh/only-export-components */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { GuestMigrateResponse, UserOut } from '../types/auth'
import { ApiHttpError, authApi, createHttpApi, isMockMode, type BriefReadyApi } from './api'
import { clearGuestSnapshot, guestStore, readGuestSnapshot } from './guestStore'
import { mockApi } from './mockApi'

export type AuthState =
  | { kind: 'loading' }
  | { kind: 'guest' }
  | { kind: 'user'; user: UserOut }

type SettledAuthState = Exclude<AuthState, { kind: 'loading' }>

export interface AuthContext {
  state: AuthState
  signup: (email: string, password: string, displayName?: string) => Promise<void>
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

export interface GuestMigrationState {
  migrationError: string
  lastMigrationMap: GuestMigrateResponse | null
  dataRevision: number
  dismissMigrationError: () => void
}

const MIGRATION_FAILURE_BANNER =
  "We couldn't move your local work to your account yet. We'll retry next sign-in."

const AuthReactContext = createContext<AuthContext | null>(null)
const ApiAdapterReactContext = createContext<BriefReadyApi | null>(null)
const GuestMigrationReactContext = createContext<GuestMigrationState>({
  migrationError: '',
  lastMigrationMap: null,
  dataRevision: 0,
  dismissMigrationError: () => {},
})

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() =>
    isMockMode ? { kind: 'guest' } : { kind: 'loading' },
  )
  const [migrationError, setMigrationError] = useState('')
  const [lastMigrationMap, setLastMigrationMap] = useState<GuestMigrateResponse | null>(null)
  const [dataRevision, setDataRevision] = useState(0)

  const stateRef = useRef<AuthState>(state)
  const waitersRef = useRef<((settled: SettledAuthState) => void)[]>([])
  const inFlightMigrationRef = useRef<Promise<GuestMigrateResponse | null> | null>(null)
  const attemptedForUserSessionRef = useRef<string | null>(null)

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

  const migratePendingGuestSnapshot = useCallback(async (userId: string): Promise<GuestMigrateResponse | null> => {
    if (isMockMode) return null
    if (inFlightMigrationRef.current) {
      return inFlightMigrationRef.current
    }
    const snapshot = readGuestSnapshot()
    if (!snapshot) {
      attemptedForUserSessionRef.current = userId
      return null
    }
    attemptedForUserSessionRef.current = userId
    const promise = authApi
      .migrateGuest(snapshot)
      .then((idMap) => {
        clearGuestSnapshot()
        setMigrationError('')
        setLastMigrationMap(idMap)
        setDataRevision((rev) => rev + 1)
        return idMap
      })
      .catch(() => {
        setMigrationError(MIGRATION_FAILURE_BANNER)
        return null
      })
      .finally(() => {
        inFlightMigrationRef.current = null
      })
    inFlightMigrationRef.current = promise
    return promise
  }, [])

  useEffect(() => {
    stateRef.current = state
    if (state.kind !== 'loading' && waitersRef.current.length > 0) {
      const pending = waitersRef.current.splice(0)
      for (const resolve of pending) {
        resolve(state)
      }
    }
    if (state.kind !== 'user') {
      attemptedForUserSessionRef.current = null
      return
    }
    if (attemptedForUserSessionRef.current !== state.user.id) {
      void migratePendingGuestSnapshot(state.user.id)
    }
  }, [state, migratePendingGuestSnapshot])

  useEffect(() => {
    if (isMockMode) return
    let active = true
    const SKIP_DEMO_KEY = 'briefready:skip-demo-autologin'
    const skipDemo = typeof window !== 'undefined' && window.sessionStorage?.getItem(SKIP_DEMO_KEY) === '1'
    authApi
      .me()
      .then((res) => {
        if (active) applyState({ kind: 'user', user: res.user })
      })
      .catch(async (err: unknown) => {
        if (!active) return
        const is401 = err instanceof ApiHttpError && err.status === 401
        if (is401 && !skipDemo) {
          try {
            const demo = await authApi.demoLogin()
            if (active) applyState({ kind: 'user', user: demo.user })
            return
          } catch {
            // Fall through to guest if the demo login is unavailable.
          }
        }
        if (active) applyState({ kind: 'guest' })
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
      createProject: async (input) => (await resolveAdapter()).createProject(input),
      renameProject: async (projectId, name) => (await resolveAdapter()).renameProject(projectId, name),
      updateProject: async (projectId, input) => (await resolveAdapter()).updateProject(projectId, input),
      deleteProject: async (projectId) => (await resolveAdapter()).deleteProject(projectId),
      getProjectContext: async (projectId) => (await resolveAdapter()).getProjectContext(projectId),
      saveProjectContext: async (projectId, sharedContext) => (await resolveAdapter()).saveProjectContext(projectId, sharedContext),
      getProjectKnowledge: async (projectId) => (await resolveAdapter()).getProjectKnowledge(projectId),
      listProjectVersions: async (projectId, limit, beforeVersion) => (await resolveAdapter()).listProjectVersions(projectId, limit, beforeVersion),
      getProjectVersion: async (projectId, versionId) => (await resolveAdapter()).getProjectVersion(projectId, versionId),
      compareProjectVersions: async (projectId, input) => (await resolveAdapter()).compareProjectVersions(projectId, input),
      getProjectRequirementLedger: async (projectId) => {
        const adapter = await resolveAdapter()
        if (!adapter.getProjectRequirementLedger) throw new Error('Project ledger unavailable in preview mode')
        return adapter.getProjectRequirementLedger(projectId)
      },
      resolveProjectRequirement: async (projectId, stableId, decision, expectedHistoryLength) => {
        const adapter = await resolveAdapter()
        if (!adapter.resolveProjectRequirement) throw new Error('Project review unavailable in preview mode')
        return adapter.resolveProjectRequirement(projectId, stableId, decision, expectedHistoryLength)
      },
      listChats: async (projectId) => (await resolveAdapter()).listChats(projectId),
      listAllChats: async () => (await resolveAdapter()).listAllChats(),
      createChat: async (projectId, title) => (await resolveAdapter()).createChat(projectId, title),
      renameChat: async (projectId, chatId, title) => (await resolveAdapter()).renameChat(projectId, chatId, title),
      deleteChat: async (projectId, chatId) => (await resolveAdapter()).deleteChat(projectId, chatId),
      listAnalyses: async (projectId, chatId) => (await resolveAdapter()).listAnalyses(projectId, chatId),
      createAnalysis: async (projectId, chatId, input, onProgress) => (await resolveAdapter()).createAnalysis(projectId, chatId, input, onProgress),
      quickAnalysis: async (body, onProgress) => (await resolveAdapter()).quickAnalysis(body, onProgress),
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

  const signup = useCallback(
    async (email: string, password: string, displayName?: string) => {
      const res = await authApi.signup({
        email,
        password,
        display_name: displayName?.trim() ? displayName.trim() : null,
      })
      applyState({ kind: 'user', user: res.user })
      await migratePendingGuestSnapshot(res.user.id)
    },
    [applyState, migratePendingGuestSnapshot],
  )

  const login = useCallback(
    async (email: string, password: string) => {
      const res = await authApi.login({ email, password })
      applyState({ kind: 'user', user: res.user })
      await migratePendingGuestSnapshot(res.user.id)
    },
    [applyState, migratePendingGuestSnapshot],
  )

  const logout = useCallback(async () => {
    try {
      await authApi.logout()
    } finally {
      setMigrationError('')
      // After an explicit sign-out we don't want the next page load to drop them
      // back into the shared demo account.
      if (typeof window !== 'undefined') {
        window.sessionStorage?.setItem('briefready:skip-demo-autologin', '1')
      }
      applyState({ kind: 'guest' })
    }
  }, [applyState])

  const dismissMigrationError = useCallback(() => {
    setMigrationError('')
  }, [])

  const value = useMemo<AuthContext>(
    () => ({ state, signup, login, logout }),
    [state, signup, login, logout],
  )

  const migrationValue = useMemo<GuestMigrationState>(
    () => ({
      migrationError,
      lastMigrationMap,
      dataRevision,
      dismissMigrationError,
    }),
    [migrationError, lastMigrationMap, dataRevision, dismissMigrationError],
  )

  return (
    <AuthReactContext.Provider value={value}>
      <ApiAdapterReactContext.Provider value={dynamicApi}>
        <GuestMigrationReactContext.Provider value={migrationValue}>
          {children}
        </GuestMigrationReactContext.Provider>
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

export function useGuestMigration(): GuestMigrationState {
  return useContext(GuestMigrationReactContext)
}
