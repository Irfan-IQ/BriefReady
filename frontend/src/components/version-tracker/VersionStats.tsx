import { AlertCircle, GitBranch, Layers, PencilLine, PlusCircle } from 'lucide-react'
import type { ProjectVersionMetadata, VersionComparison } from '../../types/projectVersions'
import { AnimatedCounter } from './AnimatedCounter'

export function VersionStats({
  current,
  totalCount,
  hasMore,
  comparison,
  loading = false,
}: {
  current?: ProjectVersionMetadata
  totalCount: number
  hasMore: boolean
  comparison: VersionComparison | null
  loading?: boolean
}) {
  if (loading) {
    return (
      <section className="pv-stats" aria-label="Loading Version Tracker summary" aria-busy="true">
        {Array.from({ length: 5 }, (_, i) => (
          <div className="pv-stat pv-skeleton-card" key={i}>
            <div className="pv-skeleton-line short" />
            <div className="pv-skeleton-line num" />
          </div>
        ))}
      </section>
    )
  }

  const hasCurrentComparison = !!comparison && !!current && comparison.target_version_id === current.id
  const conflicts = hasCurrentComparison ? comparison.summary.unresolved_conflicts : null

  return (
    <section className="pv-stats" aria-label="Version Tracker summary">
      <div className="pv-stat highlight" style={{ animationDelay: '0ms' }}>
        <span className="pv-stat-label"><GitBranch size={13} /> Current version</span>
        <strong>{current ? <>v<AnimatedCounter value={current.version_number} /></> : '—'}</strong>
      </div>
      <div className="pv-stat" style={{ animationDelay: '45ms' }}>
        <span className="pv-stat-label"><Layers size={13} /> Total versions</span>
        <strong><AnimatedCounter value={totalCount} />{hasMore ? '+' : ''}</strong>
      </div>
      <div className="pv-stat added" style={{ animationDelay: '90ms' }}>
        <span className="pv-stat-label"><PlusCircle size={13} /> Added</span>
        <strong>{hasCurrentComparison ? <AnimatedCounter value={comparison.summary.added} /> : '—'}</strong>
      </div>
      <div className="pv-stat modified" style={{ animationDelay: '135ms' }}>
        <span className="pv-stat-label"><PencilLine size={13} /> Modified</span>
        <strong>{hasCurrentComparison ? <AnimatedCounter value={comparison.summary.modified} /> : '—'}</strong>
      </div>
      <div className={`pv-stat ${conflicts && conflicts > 0 ? 'conflict' : 'clean'}`} style={{ animationDelay: '180ms' }}>
        <span className="pv-stat-label"><AlertCircle size={13} /> Contradictions</span>
        <strong>{conflicts !== null ? <AnimatedCounter value={conflicts} /> : '—'}</strong>
      </div>
    </section>
  )
}
