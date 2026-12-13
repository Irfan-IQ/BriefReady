import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLocation } from 'react-router-dom'
import { AnalysisLoadingContext } from './analysisLoadingContext'
import './analysis-loading.css'

type LoadingState = { id: number; target: string | null; ready: boolean; started: number }
const widths = [82, 64, 90, 58, 76, 70]

export function AnalysisLoadingProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<LoadingState | null>(null)
  const nextId = useRef(0)
  const start = useCallback(() => setState({ id: ++nextId.current, target: null, ready: false, started: performance.now() }), [])
  const complete = useCallback((target: string) => setState((value) => value && { ...value, target }), [])
  const fail = useCallback(() => setState(null), [])
  const ready = useCallback((path: string) => setState((value) => value?.target === path && !value.ready ? { ...value, ready: true } : value), [])
  return <AnalysisLoadingContext.Provider value={{ start, complete, fail, ready }}>
    {children}
    {state && createPortal(<LoadingScreen key={state.id} state={state} close={fail} />, document.body)}
  </AnalysisLoadingContext.Provider>
}

function LoadingScreen({ state, close }: { state: LoadingState; close: () => void }) {
  const location = useLocation()
  const [reducedMotion] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
  const [elapsed, setElapsed] = useState(0)
  const targetIsOpen = !!state.target && location.pathname === state.target
  const canReveal = state.ready && targetIsOpen && (reducedMotion || elapsed >= 2100)

  useEffect(() => {
    if (canReveal) return
    const timer = window.setInterval(() => setElapsed(performance.now() - state.started), 40)
    return () => window.clearInterval(timer)
  }, [state.started, canReveal])

  useEffect(() => {
    if (!canReveal) return
    const timer = window.setTimeout(close, reducedMotion ? 250 : 450)
    return () => window.clearTimeout(timer)
  }, [canReveal, close, reducedMotion])

  const progress = canReveal ? 100 : Math.min(90, Math.round(90 * Math.min(elapsed / 2100, 1) ** 2))
  const completedRows = canReveal ? widths.length : Math.min(5, Math.floor(Math.max(0, elapsed - 430) / 300))

  return <div className={`analysis-loading ${canReveal ? 'analysis-loading-reveal' : ''} ${reducedMotion ? 'analysis-loading-reduced' : ''}`} role="status" aria-live="polite" aria-label="Writing your brief">
    <div className="analysis-loading-bg" />
    <div className="analysis-loading-card">
      <div className="analysis-loading-head"><span>Writing your brief</span><b>{progress}%</b></div>
      <div className="analysis-loading-track"><i style={{ transform: `scaleX(${progress / 100})` }} /></div>
      <div className="analysis-loading-rows" aria-hidden="true">{widths.map((width, index) => {
        const rowProgress = reducedMotion ? 0 : Math.min(1, Math.max(0, (elapsed - 500 - index * 300) / 420))
        return <div className={`analysis-loading-row ${index < completedRows ? 'done' : ''}`} key={index}>
          <span className="analysis-loading-check"><svg viewBox="0 0 12 12" fill="none" stroke="white" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M2.5 6.5 5 9l4.5-5.5" /></svg></span>
          <span className="analysis-loading-bar"><i style={{ width: `${width}%`, transform: `scaleX(${canReveal ? 1 : rowProgress})` }} /></span>
        </div>
      })}</div>
    </div>
  </div>
}
