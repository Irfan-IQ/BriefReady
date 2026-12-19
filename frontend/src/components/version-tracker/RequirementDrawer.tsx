import { useEffect, useRef } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import type { VersionComparison, VersionGraphEdge, VersionGraphNode } from '../../types/projectVersions'

const LABELS: Record<string, string> = {
  common: 'Unchanged',
  modified: 'Modified',
  clarified: 'Clarified',
  added: 'Added',
  removed: 'Removed',
  superseded: 'Superseded',
  rejected: 'Rejected',
  uncertain: 'Uncertain',
  contradicts: 'Contradiction',
  potential_conflict: 'Potential conflict',
  supersedes: 'Supersedes',
  uncertain_match: 'Uncertain match',
}

export function RequirementDrawer({
  node,
  edge,
  comparison,
  baseNumber,
  targetNumber,
  onClose,
}: {
  node: VersionGraphNode | null | undefined
  edge?: VersionGraphEdge
  comparison: VersionComparison
  baseNumber: number
  targetNumber: number
  onClose: () => void
}) {
  const drawerRef = useRef<HTMLElement>(null)

  useEffect(() => {
    if (!node) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    drawerRef.current?.focus()
    function handleKey(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      }
    }
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('keydown', handleKey)
      previous?.focus()
    }
  }, [node, onClose])

  if (!node) return null

  const change = comparison.changes.find(
    (item) =>
      item.base?.stable_id === node.stable_requirement_id ||
      item.target?.stable_id === node.stable_requirement_id,
  )
  const isTarget = node.version_id === comparison.target_version_id
  const current = isTarget ? change?.target : change?.base
  const counterpart = isTarget ? change?.base : change?.target
  const relation = edge?.explanation || change?.explanation || 'No relationship explanation was returned.'
  const relatedConflicts = comparison.conflicts.filter(
    (conflict) =>
      conflict.related_requirement_id === node.stable_requirement_id ||
      conflict.target_requirement_id === node.stable_requirement_id ||
      conflict.base_requirement_id === node.stable_requirement_id,
  )
  const relatedIds = [
    ...new Set(
      relatedConflicts
        .flatMap((conflict) => [
          conflict.related_requirement_id,
          conflict.target_requirement_id,
          ...(conflict.base_requirement_id ? [conflict.base_requirement_id] : []),
        ])
        .filter((id) => id !== node.stable_requirement_id),
    ),
  ]
  const certainty =
    edge?.relationship === 'uncertain_match' ||
    change?.match_method === 'unresolved' ||
    relatedConflicts.some((conflict) => conflict.classification === 'uncertain')
      ? 'Uncertain'
      : change?.match_method
        ? `Confirmed by ${change.match_method.replaceAll('_', ' ')}`
        : 'Not supplied'
  const evidenceItems = [
    ...(counterpart?.evidence ?? []),
    ...(current?.evidence ?? []),
    ...relatedConflicts.flatMap((conflict) => conflict.evidence),
  ].filter((item) => item.quote)

  return (
    <div
      className="pv-drawer-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <aside
        ref={drawerRef}
        tabIndex={-1}
        className="pv-node-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Requirement inspection details"
      >
        <div className="pv-drawer-head">
          <div>
            <p className="pv-drawer-eyebrow">
              Version {isTarget ? targetNumber : baseNumber} · {LABELS[node.change_type] ?? node.change_type}
            </p>
            <code className="pv-req-id">{node.stable_requirement_id}</code>
          </div>
          <button
            type="button"
            className="pv-drawer-close"
            onClick={onClose}
            aria-label="Close requirement details"
          >
            <X size={16} />
          </button>
        </div>

        <h4>{current?.statement ?? node.label}</h4>

        <dl className="pv-drawer-meta">
          <div>
            <dt>Classification</dt>
            <dd>
              <span className={`pv-change-badge ${change?.change_type ?? node.change_type}`}>
                {LABELS[change?.change_type ?? node.change_type] ?? node.change_type}
              </span>
            </dd>
          </div>
          <div>
            <dt>Status &amp; Lifecycle</dt>
            <dd>{current?.status ?? node.status} · {current?.lifecycle ?? node.lifecycle}</dd>
          </div>
          <div>
            <dt>Relationship Certainty</dt>
            <dd>{certainty}</dd>
          </div>
          <div>
            <dt>Why BriefReady flagged this</dt>
            <dd>{relation}</dd>
          </div>
        </dl>

        <div className="pv-drawer-wordings">
          <section>
            <small>{counterpart ? `Version ${isTarget ? baseNumber : targetNumber} wording` : 'Previous wording'}</small>
            <p>{counterpart?.statement ?? 'Not present in the earlier version.'}</p>
          </section>
          <section>
            <small>Version {isTarget ? targetNumber : baseNumber} wording</small>
            <p>{current?.statement ?? 'Requirement wording unavailable.'}</p>
          </section>
        </div>

        {relatedConflicts.length > 0 && (
          <div className="pv-drawer-conflicts">
            <strong><AlertTriangle size={13} /> Conflict details</strong>
            {relatedConflicts.map((conflict) => (
              <p key={conflict.id}>
                <span>{conflict.classification.replaceAll('_', ' ')}:</span> {conflict.explanation}
              </p>
            ))}
          </div>
        )}

        {relatedIds.length > 0 && (
          <div className="pv-related-requirements">
            <strong>Related requirements</strong>
            {relatedIds.map((id) => (
              <p key={id}>{comparison.graph?.nodes.find((item) => item.stable_requirement_id === id)?.label ?? id}</p>
            ))}
          </div>
        )}

        {evidenceItems.length > 0 ? (
          <div className="pv-drawer-evidence">
            <strong>Evidence excerpts</strong>
            {evidenceItems.map((item, index) => (
              <blockquote key={`${item.source_id ?? 'evidence'}-${index}`}>
                “{item.quote}”
                {item.source_id && <cite>Source: {item.source_id}</cite>}
              </blockquote>
            ))}
          </div>
        ) : (
          <p className="pv-no-evidence">No evidence quotations were returned for this requirement.</p>
        )}
      </aside>
    </div>
  )
}
