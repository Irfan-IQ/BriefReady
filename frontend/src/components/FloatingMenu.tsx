import { useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

export function FloatingMenu({ anchor, onClose, className, children }: {
  anchor: HTMLElement
  onClose: () => void
  className: string
  children: React.ReactNode
}) {
  const menu = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  const [position, setPosition] = useState({ top: -9999, left: -9999 })
  useLayoutEffect(() => { closeRef.current = onClose }, [onClose])

  useLayoutEffect(() => {
    const update = () => {
      const element = menu.current
      if (!element || !anchor.isConnected) { closeRef.current(); return }
      const trigger = anchor.getBoundingClientRect()
      if (trigger.bottom < 0 || trigger.top > window.innerHeight || trigger.right < 0 || trigger.left > window.innerWidth) { closeRef.current(); return }
      const width = element.offsetWidth
      const height = element.offsetHeight
      const gap = 6
      const top = window.innerHeight - trigger.bottom >= height + gap || trigger.top < height + gap
        ? trigger.bottom + gap : trigger.top - height - gap
      setPosition({ top: Math.max(8, Math.min(top, window.innerHeight - height - 8)), left: Math.max(8, Math.min(trigger.right - width, window.innerWidth - width - 8)) })
    }
    const outside = (event: PointerEvent) => {
      if (!menu.current?.contains(event.target as Node) && !anchor.contains(event.target as Node)) closeRef.current()
    }
    const key = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); closeRef.current(); anchor.focus(); return }
      if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
      const items = Array.from(menu.current?.querySelectorAll<HTMLElement>('button:not(:disabled),a[href]') ?? [])
      if (!items.length) return
      event.preventDefault()
      const current = items.indexOf(document.activeElement as HTMLElement)
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
      items[next].focus()
    }
    update()
    window.addEventListener('resize', update)
    window.addEventListener('scroll', update, true)
    document.addEventListener('pointerdown', outside)
    document.addEventListener('keydown', key)
    return () => { window.removeEventListener('resize', update); window.removeEventListener('scroll', update, true); document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', key) }
  }, [anchor])

  return createPortal(<div ref={menu} className={`floating-menu ${className}`} role="menu" style={{ top: position.top, left: position.left }}>{children}</div>, document.body)
}
