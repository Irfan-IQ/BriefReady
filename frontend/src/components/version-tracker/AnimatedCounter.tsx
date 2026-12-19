import { useEffect, useRef, useState } from 'react'

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export function AnimatedCounter({
  value,
  duration = 480,
}: {
  value: number
  duration?: number
}) {
  const reduced = prefersReducedMotion()
  const [display, setDisplay] = useState(() => (reduced ? value : 0))
  const prevValueRef = useRef<number>(reduced ? value : 0)

  useEffect(() => {
    if (reduced) {
      prevValueRef.current = value
      return
    }
    const start = prevValueRef.current
    const delta = value - start
    if (delta === 0) return
    let frame = 0
    const startedAt = performance.now()
    const step = (now: number) => {
      const elapsed = now - startedAt
      const progress = Math.min(1, elapsed / duration)
      const eased = 1 - Math.pow(1 - progress, 3)
      const next = Math.round(start + delta * eased)
      setDisplay(next)
      if (progress < 1) {
        frame = requestAnimationFrame(step)
      } else {
        prevValueRef.current = value
        setDisplay(value)
      }
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [value, duration, reduced])

  return <>{reduced ? value : display}</>
}
