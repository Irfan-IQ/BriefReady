import { createContext, useContext } from 'react'

export type LoadingControls = { start: () => void; stage: (stage: string) => void; complete: (target: string) => void; fail: () => void; ready: (path: string) => void }
export const AnalysisLoadingContext = createContext<LoadingControls | null>(null)

export function useAnalysisLoading() {
  const context = useContext(AnalysisLoadingContext)
  if (!context) throw new Error('AnalysisLoadingProvider is missing')
  return context
}
