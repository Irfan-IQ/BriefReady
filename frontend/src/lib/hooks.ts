import { useCallback, useEffect, useState } from 'react'
import { useApi, useAuth, useGuestMigration } from './auth'
import type { AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, Project, ProjectKnowledge } from '../types/api'

export { useApi }

interface AsyncState<T> { data: T | null; error: string; loading: boolean }

function useAsync<T, Args extends unknown[]>(
  loader: (...args: Args) => Promise<T>,
  args: Args,
  enabled = true,
): AsyncState<T> & { reload: () => void } {
  const { state: authState } = useAuth()
  const { dataRevision } = useGuestMigration()
  const authKey = authState.kind === 'user' ? `user:${authState.user.id}:${dataRevision}` : authState.kind
  const ready = enabled && authState.kind !== 'loading'
  const key = `${authKey}:${JSON.stringify(args)}`
  const [state, setState] = useState<{ key: string; data: T | null; error: string }>({ key: '', data: null, error: '' })
  const [tick, setTick] = useState(0)

  useEffect(() => {
    if (!ready) return
    let active = true
    loader(...args)
      .then((value) => { if (active) setState({ key, data: value, error: '' }) })
      .catch((reason: Error) => { if (active) setState({ key, data: null, error: reason.message }) })
    return () => { active = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ready, tick])

  const loading = enabled && (authState.kind === 'loading' || state.key !== key)
  const reload = useCallback(() => setTick((value) => value + 1), [])
  return { data: state.key === key ? state.data : null, error: state.key === key ? state.error : '', loading, reload }
}

export function useProjects(enabled = true) {
  const api = useApi()
  return useAsync<Project[], []>(() => api.listProjects(), [], enabled)
}

export function useProject(projectId: string | undefined) {
  const { data: projects, ...rest } = useProjects()
  const project = projects?.find((item) => item.id === projectId) ?? null
  return { data: project, projects: projects ?? [], ...rest }
}

export function useProjectKnowledge(projectId: string | undefined, refreshKey = 0) {
  const api = useApi()
  return useAsync<ProjectKnowledge, [string]>(
    (id) => api.getProjectKnowledge(id),
    [projectId ?? ''],
    !!projectId && !!refreshKey.toString(),
  )
}

export function useChats(projectId: string | undefined) {
  const api = useApi()
  return useAsync<Chat[], [string]>(
    (id) => api.listChats(id),
    [projectId ?? ''],
    !!projectId,
  )
}

export function useRuns(projectId: string | undefined, chatId: string | undefined) {
  const api = useApi()
  return useAsync<AnalysisRunSummary[], [string, string]>(
    (p, c) => api.listAnalyses(p, c),
    [projectId ?? '', chatId ?? ''],
    !!projectId && !!chatId,
  )
}

export function useRun(projectId: string | undefined, chatId: string | undefined, runId: string | undefined) {
  const api = useApi()
  const enabled = !!projectId && !!chatId && !!runId
  const run = useAsync<AnalysisRun, [string, string, string]>(
    (p, c, r) => api.getAnalysis(p, c, r),
    [projectId ?? '', chatId ?? '', runId ?? ''],
    enabled,
  )
  const versions = useAsync<BriefVersion[], [string, string, string]>(
    (p, c, r) => api.listBriefVersions(p, c, r),
    [projectId ?? '', chatId ?? '', runId ?? ''],
    enabled,
  )
  return { run, versions }
}

export function useFocusComposerShortcut(
  ref: React.RefObject<{ focus: () => void } | null>,
  key = 'c',
): void {
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return
      const target = event.target as HTMLElement | null
      if (target) {
        const tag = target.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return
      }
      if (event.key !== key) return
      event.preventDefault()
      ref.current?.focus()
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [ref, key])
}
