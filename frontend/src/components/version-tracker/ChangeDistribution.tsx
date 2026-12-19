import { useState } from 'react'
import type { VersionComparisonSummary } from '../../types/projectVersions'

const SEGMENTS = [
  { key: 'added', label: 'Added' },
  { key: 'modified', label: 'Modified' },
  { key: 'clarified', label: 'Clarified' },
  { key: 'removed', label: 'Removed' },
  { key: 'superseded', label: 'Superseded' },
  { key: 'uncertain', label: 'Uncertain' },
] as const

export function ChangeDistribution({
  summary,
  loading = false,
}: {
  summary: VersionComparisonSummary | null
  loading?: boolean
}) {
  const [hovered, setHovered] = useState<string | null>(null)

  if (loading) {
    return (
      <div className="pv-distribution pv-skeleton-card" aria-busy="true" aria-label="Loading change distribution">
        <div className="pv-skeleton-line short" />
        <div className="pv-skeleton-bar" />
      </div>
    )
  }

  if (!summary) {
    return (
      <div className="pv-distribution empty">
        <div className="pv-dist-head">
          <strong>Change distribution</strong>
          <span>Select two versions to inspect the breakdown</span>
        </div>
      </div>
    )
  }

  const total = SEGMENTS.reduce((acc, seg) => acc + (summary[seg.key] ?? 0), 0)
  const active = hovered ? SEGMENTS.find((s) => s.key === hovered) : null
  const activeCount = active ? summary[active.key] ?? 0 : 0
  const activePct = total > 0 ? Math.round((activeCount / total) * 100) : 0

  return (
    <section className="pv-distribution" aria-label="Change distribution">
      <div className="pv-dist-head">
        <strong>Change distribution</strong>
        {active ? (
          <span className={`pv-dist-tooltip ${active.key}`} role="status">
            {active.label}: <strong>{activeCount}</strong> ({activePct}%)
          </span>
        ) : (
          <span>{total === 0 ? 'No changes between these versions' : `${total} classified change${total === 1 ? '' : 's'}`}</span>
        )}
      </div>
      <div className="pv-dist-bar" role="img" aria-label="Segmented distribution of requirement changes">
        {total === 0 ? (
          <div className="pv-dist-segment empty" style={{ width: '100%' }} />
        ) : (
          SEGMENTS.map((seg, idx) => {
            const count = summary[seg.key] ?? 0
            if (count <= 0) return null
            const pct = (count / total) * 100
            return (
              <button
                key={seg.key}
                type="button"
                className={`pv-dist-segment ${seg.key} ${hovered === seg.key ? 'active' : ''}`}
                style={{ width: `${pct}%`, animationDelay: `${idx * 45}ms` }}
                aria-label={`${seg.label}: ${count} (${Math.round(pct)}%)`}
                onMouseEnter={() => setHovered(seg.key)}
                onMouseLeave={() => setHovered(null)}
                onFocus={() => setHovered(seg.key)}
                onBlur={() => setHovered(null)}
              />
            )
          })
        )}
      </div>
      <div className="pv-dist-legend">
        {SEGMENTS.map((seg) => {
          const count = summary[seg.key] ?? 0
          const pct = total > 0 ? Math.round((count / total) * 100) : 0
          return (
            <button
              key={seg.key}
              type="button"
              className={`pv-dist-legend-item ${seg.key} ${hovered === seg.key ? 'active' : ''}`}
              onMouseEnter={() => setHovered(seg.key)}
              onMouseLeave={() => setHovered(null)}
              onFocus={() => setHovered(seg.key)}
              onBlur={() => setHovered(null)}
            >
              <i aria-hidden="true" />
              <span>{seg.label}</span>
              <strong>{count}</strong>
              {total > 0 && count > 0 && <small>{pct}%</small>}
            </button>
          )
        })}
      </div>
    </section>
  )
}
