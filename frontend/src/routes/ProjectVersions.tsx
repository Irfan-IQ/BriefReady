import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, ArrowUpDown, GitBranch, History, LoaderCircle, X } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useApi, useProject } from '../lib/hooks'
import type { ProjectVersionDetail, ProjectVersionMetadata, VersionComparison } from '../types/projectVersions'
import { selectVersionPair, supportsProjectSnapshot, swapVersionPair } from '../lib/projectVersionUtils'
import { VersionComparisonView } from './VersionComparisonView'
import './project-versions.css'

type View = 'timeline' | 'compare'
const formatDate = (value: string) => new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const summaryItems = [
  ['added', 'Added'], ['modified', 'Modified'], ['clarified', 'Clarified'], ['removed', 'Removed'], ['superseded', 'Superseded'], ['uncertain', 'Uncertain'],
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
  const closeSnapshot = useCallback(() => setSnapshot(null), [])
  const closeSnapshotError = useCallback(() => setSnapshotError(''), [])
  const snapshotLoadingRef = useDialogFocus(snapshotLoading)
  const snapshotErrorRef = useDialogFocus(!!snapshotError, closeSnapshotError)

  const loadHistory = useCallback(async (before?: number): Promise<ProjectVersionMetadata[]> => {
    if (!projectId) return []
    if (before) setMoreLoading(true); else setLoading(true)
    setError('')
    try {
      const response = await api.listProjectVersions(projectId, 20, before)
      setItems((current) => before ? [...current, ...response.items] : response.items)
      setNextBefore(response.next_before_version)
      return response.items
    } catch (reason) { setError((reason as Error).message); if (!before) setItems([]) }
    finally { setLoading(false); setMoreLoading(false) }
    return []
  }, [api, projectId])

  useEffect(() => { let active = true; if (!projectId) return; api.listProjectVersions(projectId, 20).then((response) => { if (!active) return; setItems(response.items); setNextBefore(response.next_before_version); setError('') }).catch((reason: Error) => { if (active) { setError(reason.message); setItems([]) } }).finally(() => { if (active) setLoading(false) }); return () => { active = false } }, [api, projectId])

  const requestedBase = query.get('base'), requestedTarget = query.get('target')
  const { base: baseId, target: targetId } = selectVersionPair(items, requestedBase, requestedTarget)

  useEffect(() => {
    if (!baseId || !targetId || baseId === targetId || !projectId) return
    let active = true
    const includeGraph = view === 'compare'
    const key = `${projectId}:${baseId}:${targetId}:${includeGraph}`
    api.compareProjectVersions(projectId, { base_version_id: baseId, target_version_id: targetId, include_graph: includeGraph })
      .then((data) => { if (active) setComparisonState({ key, value: data }) })
      .catch((reason: Error) => { if (active) setComparisonState({ key, error: reason.message }) })
    return () => { active = false }
  }, [api, baseId, targetId, projectId, view])

  const byId = useMemo(() => new Map(items.map((item) => [item.id, item])), [items])
  const comparisonKey = `${projectId}:${baseId}:${targetId}:${view === 'compare'}`
  const comparison = comparisonState?.key === comparisonKey ? comparisonState.value ?? null : null
  const compareError = comparisonState?.key === comparisonKey ? comparisonState.error ?? '' : ''
  const compareLoading = !!baseId && !!targetId && baseId !== targetId && !comparison && !compareError
  function setView(next: View) { setQuery((current) => { const params = new URLSearchParams(current); if (next === 'timeline') params.delete('view'); else params.set('view', next); return params }, { replace: true }) }
  function selectVersions(base: string, target: string) {
    setQuery((current) => { const params = new URLSearchParams(current); params.set('view', 'compare'); params.set('base', base); params.set('target', target); return params }, { replace: true })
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
    setSnapshotLoading(true); setSnapshotError(''); setSnapshot(null)
    try { setSnapshot(await api.getProjectVersion(projectId, item.id)) } catch (reason) { setSnapshotError((reason as Error).message) } finally { setSnapshotLoading(false) }
  }
  const current = items[0]
  const isEmpty = !loading && !error && items.length === 0

  if (!projectId) return null
  return <main className="pv-page">
    <Link to={`/app/p/${projectId}`} className="pv-back"><ArrowLeft size={16} /> Project overview</Link>
    <header className="pv-heading"><span className="pv-heading-icon"><GitBranch size={21} /></span><div><p className="pv-eyebrow">{projectLoading ? 'Project' : project?.name ?? 'Project'}</p><h1>Version History</h1><p>Explore how your project's requirements have evolved.</p></div></header>
    {projectError && <div className="pv-alert" role="alert">{projectError}</div>}
    <div className="pv-tabs" role="tablist" aria-label="Version history views" onKeyDown={(event) => { const tabs = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="tab"]')); const index = tabs.indexOf(document.activeElement as HTMLButtonElement); const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length : event.key === 'ArrowLeft' ? (index - 1 + tabs.length) % tabs.length : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : -1; if (next >= 0) { event.preventDefault(); tabs[next].focus(); setView(next === 0 ? 'timeline' : 'compare') } }}>
      <button type="button" id="pv-timeline-tab" role="tab" aria-controls="pv-version-panel" aria-selected={view === 'timeline'} tabIndex={view === 'timeline' ? 0 : -1} className={view === 'timeline' ? 'active' : ''} onClick={() => setView('timeline')}><History size={16} /> Timeline</button>
      <button type="button" id="pv-compare-tab" role="tab" aria-controls="pv-version-panel" aria-selected={view === 'compare'} tabIndex={view === 'compare' ? 0 : -1} className={view === 'compare' ? 'active' : ''} onClick={() => setView('compare')}><ArrowUpDown size={16} /> Compare versions</button>
    </div>
    <div role="tabpanel" id="pv-version-panel" aria-labelledby={view === 'timeline' ? 'pv-timeline-tab' : 'pv-compare-tab'} tabIndex={0}>
    {loading && <div className="pv-loading"><LoaderCircle size={18} className="pv-spin" /> Loading version history…</div>}
    {error && <div className="pv-empty pv-error" role="alert"><strong>Version history unavailable</strong><p>{error}</p><button type="button" onClick={() => void loadHistory()}>Try again</button></div>}
    {isEmpty && <div className="pv-empty"><span className="pv-empty-icon"><History size={22} /></span><strong>No versions recorded yet</strong><p>Versions appear here when BriefReady records a project requirements snapshot.</p></div>}
    {!loading && !error && items.length > 0 && <>
      <section className="pv-stats" aria-label="Version history summary">
        <Stat label="Current version" value={current ? `Version ${current.version_number}` : 'Unavailable'} />
        <Stat label="Total versions" value={nextBefore === null ? String(items.length) : `${items.length}+`} />
        <Stat label="Requirements added (latest)" value={comparison && targetId === current?.id ? String(comparison.summary.added) : 'Unavailable'} />
        <Stat label="Unresolved contradictions" value={comparison && targetId === current?.id ? String(comparison.summary.unresolved_conflicts) : 'Unavailable'} />
      </section>
      <section className="pv-panel">
        <div className="pv-panel-head"><h2>{view === 'timeline' ? 'Project timeline' : 'Compare project scope'}</h2><span>{items.length}{nextBefore ? '+' : ''} versions</span></div>
        {view === 'timeline' ? <>
          <div className="pv-timeline">{items.map((item, index) => <article className={`pv-version ${index === 0 ? 'latest' : ''}`} key={item.id} style={{ animationDelay: `${Math.min(index, 7) * 35}ms` }}>
            <span className="pv-timeline-dot" aria-hidden="true" /><div className="pv-version-card"><div className="pv-version-top"><div><h3>Version {item.version_number} {index === 0 && <span className="pv-latest">Latest</span>}</h3><time dateTime={item.created_at}>{formatDate(item.created_at)}</time></div><span className="pv-format">{item.snapshot_format === 'project_requirement_ledger' ? 'Requirements snapshot' : item.snapshot_format}</span></div>
              <p className="pv-version-description">{item.description || item.title || (item.version_number === 1 ? 'Initial snapshot' : 'Project scope update')}</p>
              <div className="pv-version-actions"><button type="button" className="pv-button secondary" onClick={() => void viewSnapshot(item)}>View snapshot</button>{item.version_number > 1 && <button type="button" className="pv-button link" onClick={() => compareWithPrevious(item)}>Compare with previous <ArrowRight size={14} /></button>}</div>
            </div></article>)}</div>
          {nextBefore && <button type="button" className="pv-load-more" onClick={() => void loadHistory(nextBefore)} disabled={moreLoading}>{moreLoading ? <LoaderCircle size={15} className="pv-spin" /> : null}{moreLoading ? 'Loading…' : 'Load more versions'}</button>}
          {items.length === 1 && <p className="pv-single-note">A comparison will be available after another version is recorded.</p>}
        </> : <>
          <div className="pv-selectors"><label>Base version<select aria-label="Base version" value={baseId} onChange={(event) => selectVersions(event.target.value, targetId)}>{items.map((item) => <option key={item.id} value={item.id}>Version {item.version_number} · {item.title}</option>)}</select></label><button type="button" className="pv-swap" aria-label="Swap versions" title="Swap versions" disabled={!baseId || !targetId || baseId === targetId} onClick={() => { const pair = swapVersionPair(baseId, targetId); selectVersions(pair.base, pair.target) }}><ArrowUpDown size={17} /></button><label>Target version<select aria-label="Target version" value={targetId} onChange={(event) => selectVersions(baseId, event.target.value)}>{items.map((item) => <option key={item.id} value={item.id}>Version {item.version_number} · {item.title}</option>)}</select></label></div>
          {items.length < 2 ? <div className="pv-empty inline"><strong>One version is not enough to compare</strong><p>Record another snapshot to see how the requirements changed.</p></div> : baseId === targetId ? <p className="pv-inline-error" role="alert">Choose two different versions to compare.</p> : compareLoading ? <div className="pv-loading"><LoaderCircle size={18} className="pv-spin" /> Comparing selected versions…</div> : compareError ? <div className="pv-empty pv-error" role="alert"><strong>Comparison unavailable</strong><p>{compareError}</p></div> : comparison && <>
            <div className="pv-direction"><strong>Version {byId.get(baseId)?.version_number ?? '—'}</strong><ArrowRight size={17} /><strong>Version {byId.get(targetId)?.version_number ?? '—'}</strong><span>{comparison.comparison_status === 'limited' ? 'Limited comparison' : 'Comparison ready'} · Semantic matching {comparison.semantic_status}</span></div>
            <div className="pv-change-chips" aria-label="Comparison summary">{summaryItems.map(([key, label]) => <span className={`pv-chip ${key}`} key={key}>{label} <strong>{comparison.summary[key]}</strong></span>)}<span className="pv-chip contradiction">Unresolved contradictions <strong>{comparison.summary.unresolved_conflicts}</strong></span></div>
            {comparison.warnings.length > 0 && <div className="pv-warning" role="status">{comparison.warnings.join(' ')}</div>}
            <VersionComparisonView comparison={comparison} baseNumber={byId.get(baseId)?.version_number ?? 0} targetNumber={byId.get(targetId)?.version_number ?? 0} />
          </>}
        </>}
      </section>
    </>}
    </div>
    {snapshotLoading && <div className="pv-modal-backdrop"><section ref={snapshotLoadingRef} tabIndex={-1} className="pv-modal" role="dialog" aria-modal="true" aria-label="Loading snapshot"><LoaderCircle className="pv-spin" /> Loading snapshot…</section></div>}
    {snapshotError && <div className="pv-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) closeSnapshotError() }}><section ref={snapshotErrorRef} tabIndex={-1} className="pv-modal" role="alertdialog" aria-modal="true"><button type="button" className="pv-close" aria-label="Close" onClick={closeSnapshotError}><X size={18} /></button><h2>Snapshot unavailable</h2><p>{snapshotError}</p></section></div>}
    {snapshot && <SnapshotDialog detail={snapshot} items={items} onClose={closeSnapshot} onCompare={(base, target) => { closeSnapshot(); selectVersions(base, target) }} />}
  </main>
}

function Stat({ label, value }: { label: string; value: string }) { return <div className="pv-stat"><span>{label}</span><strong>{value}</strong></div> }

function useDialogFocus(open: boolean, onEscape?: () => void) {
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    if (!open) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const dialog = ref.current
    dialog?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && onEscape) { event.preventDefault(); onEscape(); return }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>('button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])'))
      if (!focusable.length) { event.preventDefault(); dialog.focus(); return }
      const first = focusable[0], last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('keydown', onKeyDown); previous?.focus() }
  }, [open, onEscape])
  return ref
}

function SnapshotDialog({ detail, items, onClose, onCompare }: { detail: ProjectVersionDetail; items: ProjectVersionMetadata[]; onClose: () => void; onCompare: (base: string, target: string) => void }) {
  const [compareTo, setCompareTo] = useState(items.find((item) => item.id !== detail.id)?.id ?? '')
  const dialogRef = useDialogFocus(true, onClose)
  const isCanonical = supportsProjectSnapshot(detail.snapshot_format, detail.schema_version)
  const requirements = isCanonical && Array.isArray(detail.snapshot.requirements) ? detail.snapshot.requirements as Array<{ stable_id?: string; statement?: string; status?: string; lifecycle?: string; evidence?: Array<{ quote?: string }> }> : null
  const grouped = requirements?.reduce<Record<string, typeof requirements>>((acc, item) => { const key = item.status || 'unspecified'; (acc[key] ??= []).push(item); return acc }, {})
  return <div className="pv-modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><section ref={dialogRef} tabIndex={-1} className="pv-modal pv-snapshot-modal" role="dialog" aria-modal="true" aria-labelledby="pv-snapshot-title"><div className="pv-modal-head"><div><p className="pv-eyebrow">{detail.title}</p><h2 id="pv-snapshot-title">Version {detail.version_number} snapshot</h2><time dateTime={detail.created_at}>{formatDate(detail.created_at)}</time></div><button type="button" className="pv-close" aria-label="Close snapshot" onClick={onClose}><X size={19} /></button></div>
    {detail.description && <p className="pv-snapshot-description">{detail.description}</p>}
    {detail.source_metadata && <p className="pv-source-meta">Source: {String(detail.source_metadata.source_type ?? 'Project record')}</p>}
    {requirements ? Object.entries(grouped ?? {}).map(([status, rows]) => <section className="pv-requirement-group" key={status}><h3>{status.replaceAll('_', ' ')}</h3>{rows!.map((item, index) => <article className="pv-requirement" key={item.stable_id ?? index}><p>{item.statement || 'Requirement text unavailable.'}</p><small>{item.lifecycle || 'Lifecycle unavailable'}{item.evidence?.[0]?.quote ? ` · Evidence: “${item.evidence[0].quote}”` : ''}</small></article>)}</section>) : <div className="pv-unsupported"><strong>Unsupported snapshot format</strong><p>This version uses <code>{detail.snapshot_format}</code>. Its contents are preserved, but BriefReady cannot display its requirements in this view.</p></div>}
    <div className="pv-modal-actions"><label>Compare with<select aria-label="Compare snapshot with another version" value={compareTo} onChange={(event) => setCompareTo(event.target.value)}><option value="">Choose version</option>{items.filter((item) => item.id !== detail.id).map((item) => <option value={item.id} key={item.id}>Version {item.version_number}</option>)}</select></label><button type="button" className="pv-button primary" disabled={!compareTo} onClick={() => onCompare(detail.id, compareTo)}>Compare versions <ArrowRight size={15} /></button></div>
  </section></div>
}
