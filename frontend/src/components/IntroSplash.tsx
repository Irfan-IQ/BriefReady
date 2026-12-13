import { useEffect, useLayoutEffect, useState } from 'react'
import { createPortal } from 'react-dom'

const root = document.getElementById('intro-root')
const word = 'BriefReady'

export function IntroSplash() {
  const [visible, setVisible] = useState(Boolean(root))
  const [open, setOpen] = useState(false)
  const [reduced] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)

  useLayoutEffect(() => {
    if (!visible) return
    const previousHtml = document.documentElement.style.overflow
    const previousBody = document.body.style.overflow
    document.documentElement.style.overflow = 'hidden'
    document.body.style.overflow = 'hidden'
    return () => {
      document.documentElement.style.overflow = previousHtml
      document.body.style.overflow = previousBody
    }
  }, [visible])

  useEffect(() => {
    if (!root || !visible) return
    root.querySelector('.intro-static')?.remove()
    root.style.background = 'transparent'
    const opening = window.setTimeout(() => setOpen(true), reduced ? 250 : 2100)
    const removal = window.setTimeout(() => {
      setVisible(false)
      root.remove()
    }, reduced ? 550 : 3200)
    return () => { window.clearTimeout(opening); window.clearTimeout(removal) }
  }, [visible, reduced])

  if (!root || !visible) return null
  return createPortal(<div className={`br-intro ${open ? 'br-intro-open' : ''} ${reduced ? 'br-intro-reduced' : ''}`} role="status" aria-label="Loading BriefReady">
    <div className="br-intro-half br-intro-half-top" />
    <div className="br-intro-half br-intro-half-bottom" />
    <div className="br-intro-center">
      <div className="br-intro-glow" />
      <svg className="br-intro-logo" viewBox="0 0 120 110" aria-hidden="true">
        <defs><linearGradient id="br-intro-gradient" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#a36bea" /><stop offset="1" stopColor="#6b12cf" /></linearGradient></defs>
        <g className="br-intro-layer br-intro-layer-bottom"><path d="M12 82 60 106 108 82" fill="none" stroke="url(#br-intro-gradient)" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".65" /></g>
        <g className="br-intro-layer br-intro-layer-middle"><path d="M12 58 60 82 108 58" fill="none" stroke="url(#br-intro-gradient)" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" opacity=".85" /></g>
        <g className="br-intro-layer br-intro-layer-top"><path d="M60 8 108 32 60 56 12 32z" fill="url(#br-intro-gradient)" /></g>
      </svg>
      <div className="br-intro-word" aria-label={word}>{Array.from(word, (letter, index) => <span key={index}><i style={{ animationDelay: `${900 + index * 45}ms` }}>{letter}</i></span>)}</div>
      <p className="br-intro-tag">Messy request in. Clear brief out.</p>
    </div>
  </div>, root)
}
