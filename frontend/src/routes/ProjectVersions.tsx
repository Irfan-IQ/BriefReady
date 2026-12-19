import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, ArrowUpDown, GitBranch, History, LoaderCircle, X } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useApi, useProject } from '../lib/hooks'
import type { ProjectVersionDetail, ProjectVersionMetadata, VersionComparison } from '../types/projectVersions'
import { selectVersionPair, swapVersionPair } from '../lib/projectVersionUtils'
import { VersionStats } from '../components/version-tracker/VersionStats'
import { ChangeDistribution } from '../components/version-tracker/ChangeDistribution'
import { VersionDetailModal } from '../components/version-tracker/VersionDetailModal'
import { AnimatedCounter } from '../components/version-tracker/AnimatedCounter'
import { VersionComparisonView } from './VersionComparisonView'
import './project-versions.css'

type View = 'timeline' | 'compare'
const formatDate = (value: string) =>
  new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

const summaryItems = [
  ['added', 'Added'],
  ['modified', 'Modified'],
  ['clarified', 'Clarified'],
  ['removed', 'Removed'],
  ['superseded', 'Superseded'],
  ['uncertain', 'Uncertain'],
] as const

export function ProjectVersions() {
  const { projectId } = useParams()
  return <ProjectVersionsPage key={projectId} />
}

function ProjectVersionsPage() {
  const { projectId } = useParams()
  const api = useApi()
  const { data: project, loading: projectLoading, error: projectError } = useProject(projectId)
  const [query, setQuery] = useSearchParams()
  const view: View = query.get('view') === 'compare' ? 'compare' : 'timeline'
  const [items, setItems] = useState<ProjectVersionMetadata[]>([])
  const [nextBefore, setNextBefore] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [moreLoading, setMoreLoading] = useState(false)
  const [error, setError] = useState('')
  const [comparisonState, setComparisonState] = useState<{ key: string; value?: VersionComparison; error?: string } | null>(null)
  const [snapshot, setSnapshot] = useState<ProjectVersionDetail | null>(null)
  const [snapshotError, setSnapshotError] = useState('')
  const [snapshotLoading, setSnapshotLoading] = useState(false)
  const [expandedVersionId, setExpandedVersionId] = useState<string | null>(null)
  const [arrowPulse, setArrowPulse] = useState(0)
  const closeSnapshot = useCallback(() => setSnapshot(null), [])
  const closeSnapshotError = useCallback(() => setSnapshotError(''), [])
  const snapshotLoadingRef = useDialogFocus(snapshotLoading)
  const snapshotErrorRef = useDialogFocus(!!snapshotError, closeSnapshotError)

  useEffect(() => {
    const prevTitle = document.title
    document.title = project?.name ? `Version Tracker · ${project.name} — BriefReady` : 'Version Tracker — BriefReady'
    return () => {
      document.title = prevTitle
    }
  }, [project?.name])

  const loadHistory = useCallback(
    async (before?: number): Promise<ProjectVersionMetadata[]> => {
      if (!projectId) return []
      if (before) setMoreLoading(true)
      else setLoading(true)
      setError('')
      try {
        const response = await api.listProjectVersions(projectId, 20, before)
        setItems((current) => (before ? [...current, ...response.items] : response.items))
        setNextBefore(response.next_before_version)
        return response.items
      } catch (reason) {
        setError((reason as Error).message)
        if (!before) setItems([])
      } finally {
        setLoading(false)
        setMoreLoading(false)
      }
      return []
    },
    [api, projectId],
  )

  useEffect(() => {
    let active = true
    if (!projectId) return
    api
      .listProjectVersions(projectId, 20)
      .then((response) => {
        if (!active) return
        setItems(response.items)
        setNextBefore(response.next_before_version)
        setError('')
      })
      .catch((reason: Error) => {
        if (active) {
          setError(reason.message)
          setItems([])
        }
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, projectId])

  const requestedBase = query.get('base')
  const requestedTarget = query.get('target')
  const { base: baseId, target: targetId } = selectVersionPair(items, requestedBase, requestedTarget)

  useEffect(() => {
    if (!baseId || !targetId || baseId === targetId || !projectId) return
    let active = true
    const includeGraph = view === 'compare'
    const key = `${projectId}:${baseId}:${targetId}:${includeGraph}`
    api
      .compareProjectVersions(projectId, { base_version_id: baseId, target_version_id: targetId, include_graph: includeGraph })
      .then((data) => {
        if (active) setComparisonState({ key, value: data })
      })
      .catch((reason: Error) => {
        if (active) setComparisonState({ key, error: reason.message })
      })
    return () => {
      active = false
    }
  }, [api, baseId, targetId, projectId, view])

  const byId = useMemo(() => new Map(items.map((item) => [item.id, item])), [items])
  const comparisonKey = `${projectId}:${baseId}:${targetId}:${view === 'compare'}`
  const comparison = comparisonState?.key === comparisonKey ? comparisonState.value ?? null : null
  const compareError = comparisonState?.key === comparisonKey ? comparisonState.error ?? '' : ''
  const compareLoading = !!baseId && !!targetId && baseId !== targetId && !comparison && !compareError

  function setView(next: View) {
    setQuery(
      (current) => {
        const params = new URLSearchParams(current)
        if (next === 'timeline') params.delete('view')
        else params.set('view', next)
        return params
      },
      { replace: true },
    )
  }

  function selectVersions(base: string, target: string) {
    setArrowPulse((n) => n + 1)
    setQuery(
      (current) => {
        const params = new URLSearchParams(current)
        params.set('view', 'compare')
        params.set('base', base)
        params.set('target', target)
        return params
      },
      { replace: true },
    )
  }

  async function compareWithPrevious(version: ProjectVersionMetadata) {
    let previous = items.find((item) => item.version_number === version.version_number - 1)
    if (!previous && nextBefore && version.version_number === Math.min(...items.map((item) => item.version_number))) {
      const older = await loadHistory(nextBefore)
      previous = older.find((item) => item.version_number === version.version_number - 1)
    }
    if (previous) selectVersions(previous.id, version.id)
  }

  async function viewSnapshot(item: ProjectVersionMetadata) {
    if (!projectId) return
    setSnapshotLoading(true)
    setSnapshotError('')
    setSnapshot(null)
    try {
      setSnapshot(await api.getProjectVersion(projectId, item.id))
    } catch (reason) {
      setSnapshotError((reason as Error).message)
    } finally {
      setSnapshotLoading(false)
    }
  }

  const current = items[0]
  const isEmpty = !loading && !error && items.length === 0
  const baseMeta = byId.get(baseId)
  const targetMeta = byId.get(targetId)

  if (!projectId) return null

  return (
    <main className="pv-page">
      <nav className="pv-breadcrumb" aria-label="Breadcrumb">
        <Link to={`/app/p/${projectId}`} className="pv-back">
          <ArrowLeft size={15} /> {projectLoading ? 'Project' : project?.name ?? 'Project overview'}
        </Link>
        <span aria-hidden="true">/</span>
        <span className="pv-breadcrumb-current">Version Tracker</span>
      </nav>

      <header className="pv-hero">
        <div className="pv-hero-aura" aria-hidden="true" />
        <div className="pv-heading">
          <span className="pv-heading-icon">
            <GitBranch size={22} />
          </span>
          <div className="pv-heading-copy">
            <p className="pv-eyebrow">PROJECT INTELLIGENCE / VERSION TRACKER</p>
            <h1>Version Tracker</h1>
            <p>Every requirement has a history. Explore how your project changes, evolves, and takes shape.</p>
          </div>
          {current && (
            <div className="pv-hero-badge">
              <span>{project?.name ?? 'Project'}</span>
              <strong>Version {current.version_number}</strong>
            </div>
          )}
        </div>
      </header>

      {projectError && (
        <div className="pv-alert" role="alert">
          {projectError}
        </div>
      )}

      <div
        className="pv-tabs"
        role="tablist"
        aria-label="Version Tracker views"
        onKeyDown={(event) => {
          const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]'))
          const index = tabs.indexOf(document.activeElement as HTMLButtonElement)
          const next =
            event.key === 'ArrowRight'
              ? (index + 1) % tabs.length
              : event.key === 'ArrowLeft'
                ? (index - 1 + tabs.length) % tabs.length
                : event.key === 'Home'
                  ? 0
                  : event.key === 'End'
                    ? tabs.length - 1
                    : -1
          if (next >= 0) {
            event.preventDefault()
            tabs[next].focus()
            setView(next === 0 ? 'timeline' : 'compare')
          }
        }}
      >
        <button
          type="button"
          id="pv-timeline-tab"
          role="tab"
          aria-controls="pv-version-panel"
          aria-selected={view === 'timeline'}
          tabIndex={view === 'timeline' ? 0 : -1}
          className={view === 'timeline' ? 'active' : ''}
          onClick={() => setView('timeline')}
        >
          <History size={16} /> Timeline
        </button>
        <button
          type="button"
          id="pv-compare-tab"
          role="tab"
          aria-controls="pv-version-panel"
          aria-selected={view === 'compare'}
          tabIndex={view === 'compare' ? 0 : -1}
          className={view === 'compare' ? 'active' : ''}
          onClick={() => setView('compare')}
        >
          <ArrowUpDown size={16} /> Compare versions
        </button>
      </div>

      <div
        role="tabpanel"
        id="pv-version-panel"
        aria-labelledby={view === 'timeline' ? 'pv-timeline-tab' : 'pv-compare-tab'}
        tabIndex={0}
      >
        {loading && (
          <>
            <VersionStats totalCount={0} hasMore={false} comparison={null} loading />
            <div className="pv-panel pv-skeleton-panel" aria-busy="true" aria-label="Loading Version Tracker timeline">
              {Array.from({ length: 3 }, (_, idx) => (
                <div className="pv-skeleton-row" key={idx}>
                  <div className="pv-skeleton-line short" />
                  <div className="pv-skeleton-line full" />
                </div>
              ))}
            </div>
          </>
        )}

        {error && (
          <div className="pv-empty pv-error" role="alert">
            <strong>Version history unavailable</strong>
            <p>{error}</p>
            <button type="button" onClick={() => void loadHistory()}>
              Try again
            </button>
          </div>
        )}

        {isEmpty && (
          <div className="pv-empty">
            <span className="pv-empty-icon">
              <History size={22} />
            </span>
            <strong>No versions recorded yet</strong>
            <p>
              Versions appear here automatically whenever BriefReady records a canonical project requirements snapshot.
            </p>
          </div>
        )}

        {!loading && !error && items.length > 0 && (
          <>
            <VersionStats
              current={current}
              totalCount={items.length}
              hasMore={nextBefore !== null}
              comparison={comparison}
            />
            {items.length >= 2 && (
              <ChangeDistribution
                summary={comparison?.summary ?? null}
                loading={compareLoading && !comparison}
              />
            )}

            <section className="pv-panel" key={view}>
              <div className="pv-panel-head">
                <h2>{view === 'timeline' ? 'Project timeline' : 'Compare project scope'}</h2>
                <span>
                  {items.length}
                  {nextBefore ? '+' : ''} recorded version{items.length === 1 ? '' : 's'}
                </span>
              </div>

              {view === 'timeline' ? (
                <>
                  <div className="pv-timeline">
                    {items.map((item, index) => {
                      const isExpanded = expandedVersionId === item.id
                      return (
                        <article
                          className={`pv-version ${index === 0 ? 'latest' : ''} ${isExpanded ? 'expanded' : ''}`}
                          key={item.id}
                          style={{ animationDelay: `${Math.min(index, 8) * 55}ms` }}
                        >
                          <span className="pv-timeline-dot" aria-hidden="true" />
                          <div
                            className="pv-version-card"
                            onClick={() => setExpandedVersionId((curr) => (curr === item.id ? null : item.id))}
                          >
                            <div className="pv-version-top">
                              <div>
                                <h3>
                                  Version {item.version_number}
                                  {item.title && <span className="pv-version-title">· {item.title}</span>}
                                  {index === 0 && <span className="pv-latest">Latest</span>}
                                </h3>
                                <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
                              </div>
                              <span className="pv-format">
                                {item.snapshot_format === 'project_requirement_ledger'
                                  ? 'Requirements snapshot'
                                  : item.snapshot_format}
                              </span>
                            </div>

                            <p className="pv-version-description">
                              {item.description ||
                                (item.version_number === 1 ? 'Initial canonical snapshot' : 'Project scope update')}
                            </p>

                            {isExpanded && (
                              <div className="pv-version-meta-expand">
                                <span>Schema v{item.schema_version}</span>
                                <span>Snapshot format: {item.snapshot_format}</span>
                              </div>
                            )}

                            <div className="pv-version-actions">
                              <button
                                type="button"
                                className="pv-button secondary"
                                onClick={(event) => {
                                  event.stopPropagation()
                                  void viewSnapshot(item)
                                }}
                              >
                                View details
                              </button>
                              {item.version_number > 1 && (
                                <button
                                  type="button"
                                  className="pv-button link"
                                  onClick={(event) => {
                                    event.stopPropagation()
                                    void compareWithPrevious(item)
                                  }}
                                >
                                  Compare with previous <ArrowRight size={14} />
                                </button>
                              )}
                            </div>
                          </div>
                        </article>
                      )
                    })}
                  </div>
                  {nextBefore && (
                    <button
                      type="button"
                      className="pv-load-more"
                      onClick={() => void loadHistory(nextBefore)}
                      disabled={moreLoading}
                    >
                      {moreLoading ? <LoaderCircle size={15} className="pv-spin" /> : null}
                      {moreLoading ? 'Loading…' : 'Load more versions'}
                    </button>
                  )}
                  {items.length === 1 && (
                    <p className="pv-single-note">
                      A comparison will be available after another version is recorded.
                    </p>
                  )}
                </>
              ) : (
                <>
                  <div className="pv-selectors">
                    <div className="pv-selector-card">
                      <label>
                        <span>BASE VERSION</span>
                        <select
                          aria-label="Base version"
                          value={baseId}
                          onChange={(event) => selectVersions(event.target.value, targetId)}
                        >
                          {items.map((item) => (
                            <option key={item.id} value={item.id}>
                              Version {item.version_number}
                              {item.title ? ` · ${item.title}` : ''}
                            </option>
                          ))}
                        </select>
                      </label>
                      {baseMeta && <time dateTime={baseMeta.created_at}>{formatDate(baseMeta.created_at)}</time>}
                    </div>

                    <div className="pv-selector-bridge">
                      <span key={arrowPulse} className="pv-bridge-arrow" aria-hidden="true">
                        <ArrowRight size={18} />
                      </span>
                      <button
                        type="button"
                        className="pv-swap"
                        aria-label="Swap versions"
                        title="Swap base and target versions"
                        disabled={!baseId || !targetId || baseId === targetId}
                        onClick={() => {
                          const pair = swapVersionPair(baseId, targetId)
                          selectVersions(pair.base, pair.target)
                        }}
                      >
                        <ArrowUpDown size={15} />
                      </button>
                    </div>

                    <div className="pv-selector-card target">
                      <label>
                        <span>TARGET VERSION</span>
                        <select
                          aria-label="Target version"
                          value={targetId}
                          onChange={(event) => selectVersions(baseId, event.target.value)}
                        >
                          {items.map((item) => (
                            <option key={item.id} value={item.id}>
                              Version {item.version_number}
                              {item.title ? ` · ${item.title}` : ''}
                            </option>
                          ))}
                        </select>
                      </label>
                      {targetMeta && <time dateTime={targetMeta.created_at}>{formatDate(targetMeta.created_at)}</time>}
                    </div>
                  </div>

                  {items.length < 2 ? (
                    <div className="pv-empty inline">
                      <strong>One version is not enough to compare</strong>
                      <p>Record another snapshot to see how the requirements changed.</p>
                    </div>
                  ) : baseId === targetId ? (
                    <p className="pv-inline-error" role="alert">
                      Choose two different versions to compare.
                    </p>
                  ) : compareLoading ? (
                    <div className="pv-compare-skeleton" aria-busy="true" aria-label="Comparing selected versions">
                      <div className="pv-skeleton-line full" />
                      <div className="pv-skeleton-bar tall" />
                    </div>
                  ) : compareError ? (
                    <div className="pv-empty pv-error" role="alert">
                      <strong>Comparison unavailable</strong>
                      <p>{compareError}</p>
                    </div>
                  ) : (
                    comparison && (
                      <>
                        <div className="pv-direction">
                          <strong>Version {baseMeta?.version_number ?? '—'}</strong>
                          <ArrowRight size={16} />
                          <strong>Version {targetMeta?.version_number ?? '—'}</strong>
                          <span>
                            {comparison.comparison_status === 'limited' ? 'Limited comparison' : 'Comparison ready'} · Semantic matching {comparison.semantic_status}
                          </span>
                        </div>
                        <div className="pv-change-chips" aria-label="Comparison summary">
                          {summaryItems.map(([key, label]) => (
                            <span className={`pv-chip ${key}`} key={key}>
                              {label}{' '}
                              <strong>
                                <AnimatedCounter value={comparison.summary[key]} duration={380} />
                              </strong>
                            </span>
                          ))}
                          <span className="pv-chip contradiction">
                            Unresolved contradictions{' '}
                            <strong>
                              <AnimatedCounter value={comparison.summary.unresolved_conflicts} duration={380} />
                            </strong>
                          </span>
                        </div>
                        {comparison.warnings.length > 0 && (
                          <div className="pv-warning" role="status">
                            {comparison.warnings.join(' ')}
                          </div>
                        )}
                        <VersionComparisonView
                          comparison={comparison}
                          baseNumber={baseMeta?.version_number ?? 0}
                          targetNumber={targetMeta?.version_number ?? 0}
                        />
                      </>
                    )
                  )}
                </>
              )}
            </section>
          </>
        )}
      </div>

      {snapshotLoading && (
        <div className="pv-modal-backdrop">
          <section ref={snapshotLoadingRef} tabIndex={-1} className="pv-modal" role="dialog" aria-modal="true" aria-label="Loading snapshot">
            <LoaderCircle className="pv-spin" /> Loading snapshot…
          </section>
        </div>
      )}
      {snapshotError && (
        <div
          className="pv-modal-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) closeSnapshotError()
          }}
        >
          <section ref={snapshotErrorRef} tabIndex={-1} className="pv-modal" role="alertdialog" aria-modal="true">
            <button type="button" className="pv-close" aria-label="Close" onClick={closeSnapshotError}>
              <X size={18} />
            </button>
            <h2>Snapshot unavailable</h2>
            <p>{snapshotError}</p>
          </section>
        </div>
      )}
      {snapshot && (
        <VersionDetailModal
          detail={snapshot}
          items={items}
          onClose={closeSnapshot}
          onCompare={(base, target) => {
            closeSnapshot()
            selectVersions(base, target)
          }}
        />
      )}
    </main>
  )
}

function useDialogFocus(open: boolean, onEscape?: () => void) {
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const dialog = ref.current
    dialog?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && onEscape) {
        event.preventDefault()
        onEscape()
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])',
        ),
      )
      if (!focusable.length) {
        event.preventDefault()
        dialog.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      previous?.focus()
    }
  }, [open, onEscape])
  return ref
}
