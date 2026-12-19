import { useEffect, useRef, useState } from 'react'
import { ArrowRight, X } from 'lucide-react'
import type { ProjectVersionDetail, ProjectVersionMetadata } from '../../types/projectVersions'
import { supportsProjectSnapshot } from '../../lib/projectVersionUtils'

const formatDate = (value: string) =>
  new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function VersionDetailModal({
  detail,
  items,
  onClose,
  onCompare,
}: {
  detail: ProjectVersionDetail
  items: ProjectVersionMetadata[]
  onClose: () => void
  onCompare: (base: string, target: string) => void
}) {
  const [compareTo, setCompareTo] = useState(items.find((item) => item.id !== detail.id)?.id ?? '')
  const dialogRef = useRef<HTMLElement>(null)

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    dialogRef.current?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      previous?.focus()
    }
  }, [onClose])

  const isCanonical = supportsProjectSnapshot(detail.snapshot_format, detail.schema_version)
  const requirements =
    isCanonical && Array.isArray(detail.snapshot.requirements)
      ? (detail.snapshot.requirements as Array<{
          stable_id?: string
          statement?: string
          status?: string
          lifecycle?: string
          evidence?: Array<{ quote?: string }>
        }>)
      : null
  const grouped = requirements?.reduce<Record<string, NonNullable<typeof requirements>>>((acc, item) => {
    const key = item.status || 'unspecified'
    ;(acc[key] ??= []).push(item)
    return acc
  }, {})

  return (
    <div
      className="pv-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        ref={dialogRef}
        tabIndex={-1}
        className="pv-modal pv-snapshot-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="pv-snapshot-title"
      >
        <div className="pv-modal-head">
          <div>
            <p className="pv-eyebrow">Version Tracker · Snapshot</p>
            <h2 id="pv-snapshot-title">
              Version {detail.version_number}
              {detail.title ? ` — ${detail.title}` : ''}
            </h2>
            <time dateTime={detail.created_at}>{formatDate(detail.created_at)}</time>
          </div>
          <button type="button" className="pv-close" aria-label="Close snapshot" onClick={onClose}>
            <X size={19} />
          </button>
        </div>

        <div className="pv-modal-meta-row">
          <span className="pv-format">
            {isCanonical ? 'Canonical requirements snapshot' : detail.snapshot_format}
          </span>
          {requirements && (
            <span className="pv-format">
              {requirements.length} requirement{requirements.length === 1 ? '' : 's'}
            </span>
          )}
          {detail.source_metadata && (
            <span className="pv-format">
              Trigger: {String(detail.source_metadata.trigger ?? detail.source_metadata.source_type ?? 'project record').replaceAll('_', ' ')}
            </span>
          )}
        </div>

        {detail.description && <p className="pv-snapshot-description">{detail.description}</p>}

        {requirements ? (
          Object.entries(grouped ?? {}).map(([status, rows]) => (
            <section className="pv-requirement-group" key={status}>
              <h3>{status.replaceAll('_', ' ')} ({rows.length})</h3>
              {rows.map((item, index) => (
                <article className="pv-requirement" key={item.stable_id ?? index}>
                  <p>{item.statement || 'Requirement text unavailable.'}</p>
                  <small>
                    {item.lifecycle || 'Lifecycle unavailable'}
                    {item.evidence?.[0]?.quote ? ` · Evidence: “${item.evidence[0].quote}”` : ''}
                  </small>
                </article>
              ))}
            </section>
          ))
        ) : (
          <div className="pv-unsupported">
            <strong>Unsupported snapshot format</strong>
            <p>
              This version uses <code>{detail.snapshot_format}</code>. Its contents are preserved, but BriefReady cannot display its requirements in this view.
            </p>
          </div>
        )}

        <div className="pv-modal-actions">
          <label>
            Compare with
            <select
              aria-label="Compare snapshot with another version"
              value={compareTo}
              onChange={(event) => setCompareTo(event.target.value)}
            >
              <option value="">Choose version</option>
              {items
                .filter((item) => item.id !== detail.id)
                .map((item) => (
                  <option value={item.id} key={item.id}>
                    Version {item.version_number}
                    {item.title ? ` · ${item.title}` : ''}
                  </option>
                ))}
            </select>
          </label>
          <button
            type="button"
            className="pv-button primary"
            disabled={!compareTo}
            onClick={() => onCompare(detail.id, compareTo)}
          >
            Compare versions <ArrowRight size={15} />
          </button>
        </div>
      </section>
    </div>
  )
}
