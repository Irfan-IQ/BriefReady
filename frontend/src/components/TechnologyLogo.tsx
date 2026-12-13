import { useState } from 'react'
import { Boxes } from 'lucide-react'
import { resolveCompoundLogos, type LogoAsset } from '../lib/technologyLogos'

interface Props {
  name: string
  size?: number
  className?: string
}

/**
 * Renders the logo(s) for a technology name. Falls back to a neutral icon when
 * nothing resolves. For compound names like "Node.js (Express)" it renders a
 * small stack of logos in source order.
 */
export function TechnologyLogo({ name, size = 40, className }: Props) {
  const { assets, unresolved } = resolveCompoundLogos(name)
  if (assets.length === 0) {
    return (
      <span
        className={`tech-logo tech-logo-fallback ${className ?? ''}`}
        style={{ width: size, height: size }}
        aria-hidden
        title={unresolved.join(', ') || name}
      >
        <Boxes size={Math.round(size * 0.55)} />
      </span>
    )
  }
  if (assets.length === 1) {
    return <SingleLogo asset={assets[0]} size={size} className={className} />
  }
  return (
    <span className={`tech-logo tech-logo-group ${className ?? ''}`} style={{ height: size }} aria-hidden>
      {assets.map((asset) => (
        <SingleLogo key={asset.key} asset={asset} size={Math.round(size * 0.78)} />
      ))}
    </span>
  )
}

function SingleLogo({ asset, size, className }: { asset: LogoAsset; size: number; className?: string }) {
  const [failed, setFailed] = useState(false)
  if (failed) {
    return (
      <span
        className={`tech-logo tech-logo-fallback ${className ?? ''}`}
        style={{ width: size, height: size }}
        aria-hidden
        title={asset.label}
      >
        <Boxes size={Math.round(size * 0.55)} />
      </span>
    )
  }
  return (
    <img
      className={`tech-logo tech-logo-${asset.source} ${className ?? ''}`}
      style={{ width: size, height: size }}
      src={asset.src}
      alt={asset.label}
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
    />
  )
}
