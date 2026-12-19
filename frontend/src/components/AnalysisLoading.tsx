import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useLocation } from 'react-router-dom'
import { AnalysisLoadingContext } from './analysisLoadingContext'
import './analysis-loading.css'

type LoadingState = { id: number; target: string | null; ready: boolean; started: number; stage: string }
const widths = [82, 64, 90, 58, 76, 70]
const minimumDuration = 3300

export function AnalysisLoadingProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<LoadingState | null>(null)
  const nextId = useRef(0)
  const start = useCallback(() => setState({ id: ++nextId.current, target: null, ready: false, started: performance.now(), stage: 'Analyzing request' }), [])
  const stage = useCallback((stage: string) => setState((value) => value && { ...value, stage }), [])
  const complete = useCallback((target: string) => setState((value) => value && { ...value, target, stage: 'Analysis saved' }), [])
  const fail = useCallback(() => setState(null), [])
  const ready = useCallback((path: string) => setState((value) => value?.target === path && !value.ready ? { ...value, ready: true } : value), [])
  return <AnalysisLoadingContext.Provider value={{ start, stage, complete, fail, ready }}>
    {children}
    {state && createPortal(<LoadingScreen key={state.id} state={state} close={fail} />, document.body)}
  </AnalysisLoadingContext.Provider>
}

function LoadingScreen({ state, close }: { state: LoadingState; close: () => void }) {
  const location = useLocation()
  const [reducedMotion] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
  const [elapsed, setElapsed] = useState(0)
  const [revealing, setRevealing] = useState(false)
  const [movement, setMovement] = useState<string>()
  const card = useRef<HTMLDivElement>(null)
  const targetIsOpen = !!state.target && location.pathname === state.target
  const canReveal = state.ready && targetIsOpen && (reducedMotion || elapsed >= minimumDuration)

  useEffect(() => {
    const previousHtml = document.documentElement.style.overflow
    const previousBody = document.body.style.overflow
    document.documentElement.style.overflow = 'hidden'
    document.body.style.overflow = 'hidden'
    return () => {
      document.documentElement.style.overflow = previousHtml
      document.body.style.overflow = previousBody
    }
  }, [])

  useEffect(() => {
    if (revealing) return
    const timer = window.setInterval(() => setElapsed(performance.now() - state.started), 40)
    return () => window.clearInterval(timer)
  }, [state.started, revealing])

  useEffect(() => {
    if (!canReveal) return
    // Let the final line and checkmark land before the card joins the brief.
    const finishTimer = window.setTimeout(() => setRevealing(true), reducedMotion ? 0 : 650)
    return () => window.clearTimeout(finishTimer)
  }, [canReveal, reducedMotion])

  useEffect(() => {
    if (!revealing) return
    const target = document.querySelector('.br-overall')
    if (target && card.current && !reducedMotion) {
      const destination = target.getBoundingClientRect()
      const source = card.current.getBoundingClientRect()
      setMovement(`translate(${destination.left + destination.width / 2 - source.left - source.width / 2}px, ${destination.top + destination.height / 2 - source.top - source.height / 2}px) scale(${destination.width / source.width}, ${destination.height / source.height})`)
    }
    const timer = window.setTimeout(close, reducedMotion ? 250 : target ? 1000 : 500)
    return () => window.clearTimeout(timer)
  }, [revealing, close, reducedMotion])

  // The work can take longer than the demo. Approach the end while waiting,
  // and only show 100% once the result is loaded on its destination page.
  const progress = canReveal ? 1 : Math.min(0.92, 0.92 * (1 - Math.exp(-elapsed / 4500)))
  const completedRows = canReveal ? widths.length : Math.floor(progress * widths.length)

  return <div className={`analysis-loading ${revealing ? 'analysis-loading-reveal' : ''} ${reducedMotion ? 'analysis-loading-reduced' : ''}`} role="status" aria-live="polite" aria-label="Writing your brief">
    <div className="analysis-loading-bg" />
    <div className="analysis-loading-card" ref={card} style={movement ? { transform: movement } : undefined}>
      <div className="analysis-loading-head"><span>Writing your brief</span><b>{Math.round(progress * 100)}%</b></div>
      <div className="analysis-loading-track"><i style={{ transform: `scaleX(${progress})` }} /></div>
      <div className="analysis-loading-rows" aria-hidden="true">{widths.map((width, index) => {
        const rowProgress = Math.max(0, Math.min(1, progress * widths.length - index))
        return <div className={`analysis-loading-row ${index < completedRows ? 'done' : ''}`} key={index}>
          <span className="analysis-loading-check"><svg viewBox="0 0 12 12" fill="none" stroke="white" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M2.5 6.5 5 9l4.5-5.5" /></svg></span>
          <span className="analysis-loading-bar"><i style={{ width: `${width}%`, transform: `scaleX(${canReveal ? 1 : rowProgress})` }} /></span>
        </div>
      })}</div>
      <p className="analysis-loading-note">{state.stage}. This can take a little time.</p>
    </div>
  </div>
}
