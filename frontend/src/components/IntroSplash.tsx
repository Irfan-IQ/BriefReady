import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

const LAYER_START_MS = 150
const LAYER_DURATION_MS = 950
const LAYER_STAGGER_MS = 170
const GLOW_START_MS = 900
const WORD_START_MS = 900
const WORD_DURATION_MS = 650
const LETTER_STAGGER_MS = 45
const TAG_START_MS = 1200
const CURTAIN_START_MS = 2100
const CURTAIN_DURATION_MS = 1000
const REMOVE_MS = 3200
const FONT_WAIT_CAP_MS = 800
const HARD_CAP_MS = 4500
const REDUCED_HOLD_MS = 500
const REDUCED_FADE_MS = 300
const WORD = 'BriefReady'

const introRoot = document.getElementById('intro-root')

export function IntroSplash() {
  const [visible, setVisible] = useState(Boolean(introRoot))
  const [wordReady, setWordReady] = useState(false)
  const [open, setOpen] = useState(false)
  const [reducedFade, setReducedFade] = useState(false)
  const [reducedMotion] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
  const cleanupTimer = useRef<number | null>(null)

  useLayoutEffect(() => {
    introRoot?.querySelector('.intro-static')?.remove()
    if (introRoot) introRoot.style.background = 'transparent'
  }, [])

  useLayoutEffect(() => {
    if (!visible) introRoot?.remove()
  }, [visible])

  useEffect(() => {
    if (cleanupTimer.current !== null) window.clearTimeout(cleanupTimer.current)
    if (!visible || !introRoot) return

    let alive = true
    const timers: number[] = []
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    const later = (callback: () => void, delay: number) => {
      timers.push(window.setTimeout(() => { if (alive) callback() }, delay))
    }
    const wait = (delay: number) => new Promise<void>((resolve) => { later(resolve, delay) })
    const finish = () => {
      document.body.style.overflow = previousOverflow
      setVisible(false)
    }

    try {
      if (reducedMotion) {
        later(() => setReducedFade(true), REDUCED_HOLD_MS)
        later(finish, REDUCED_HOLD_MS + REDUCED_FADE_MS)
      } else {
        if (typeof Element.prototype.animate !== 'function') throw new Error('Animation API unavailable')
        void Promise.all([
          wait(WORD_START_MS),
          Promise.race([document.fonts.ready, wait(FONT_WAIT_CAP_MS)]),
        ]).then(() => { if (alive) setWordReady(true) }).catch(finish)
        later(() => setOpen(true), CURTAIN_START_MS)
        later(finish, REMOVE_MS)
      }
      later(finish, HARD_CAP_MS)
    } catch {
      finish()
    }

    return () => {
      alive = false
      timers.forEach(window.clearTimeout)
      document.body.style.overflow = previousOverflow
      cleanupTimer.current = window.setTimeout(() => introRoot.remove(), 0)
    }
  }, [visible, reducedMotion])

  if (!introRoot || !visible) return null

  return createPortal(
    <div
      className={`br-intro ${open ? 'br-intro-open' : ''} ${wordReady ? 'br-intro-word-ready' : ''} ${reducedMotion ? 'br-intro-reduced' : ''} ${reducedFade ? 'br-intro-reduced-fade' : ''}`}
      style={{
        '--br-intro-layer-start': `${LAYER_START_MS}ms`,
        '--br-intro-layer-duration': `${LAYER_DURATION_MS}ms`,
        '--br-intro-layer-stagger': `${LAYER_STAGGER_MS}ms`,
        '--br-intro-glow-start': `${GLOW_START_MS}ms`,
        '--br-intro-word-duration': `${WORD_DURATION_MS}ms`,
        '--br-intro-letter-stagger': `${LETTER_STAGGER_MS}ms`,
        '--br-intro-tag-start': `${TAG_START_MS}ms`,
        '--br-intro-curtain-duration': `${CURTAIN_DURATION_MS}ms`,
        '--br-intro-reduced-fade-duration': `${REDUCED_FADE_MS}ms`,
      } as React.CSSProperties}
    >
      <div className="br-intro-half br-intro-half-top" aria-hidden="true" />
      <div className="br-intro-half br-intro-half-bottom" aria-hidden="true" />
      <div className="br-intro-center" aria-hidden="true">
        <div className="br-intro-glow" />
        <svg className="br-intro-logo" viewBox="0 0 120 110">
          <defs><linearGradient id="br-intro-gradient" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#c4b5fd" /><stop offset="1" stopColor="#7c3aed" /></linearGradient></defs>
          <g className="br-intro-layer br-intro-layer-bottom"><path d="M12 82 60 106 108 82" fill="none" stroke="url(#br-intro-gradient)" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".65" /></g>
          <g className="br-intro-layer br-intro-layer-middle"><path d="M12 58 60 82 108 58" fill="none" stroke="url(#br-intro-gradient)" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".85" /></g>
          <g className="br-intro-layer br-intro-layer-top"><path d="M60 8 108 32 60 56 12 32z" fill="url(#br-intro-gradient)" /></g>
        </svg>
        <div className="br-intro-word" aria-label={WORD}>
          {Array.from(WORD, (letter, index) => <span key={index}><i style={{ animationDelay: `${index * LETTER_STAGGER_MS}ms` }}>{letter}</i></span>)}
        </div>
        <p className="br-intro-tag">Messy request in. Clear brief out.</p>
      </div>
    </div>,
    introRoot,
  )
}
