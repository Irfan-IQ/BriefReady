import { useEffect, useMemo, useState } from 'react'
import { History, FileText, Plus, Minus, ArrowRight, GitCompare } from 'lucide-react'
import { useApi } from '../lib/hooks'
import type { AnalysisRun, AnalysisRunSummary, BriefVersion, ExtractedRequirement, RequirementStatus } from '../types/api'

interface Props {
  projectId: string
  chatId: string
  runId: string
  currentRun: AnalysisRun
  runSummaries: AnalysisRunSummary[]
  versions: BriefVersion[]
}

type DiffLine = { kind: 'same' | 'added' | 'removed'; text: string }

function diffLines(before: string, after: string): DiffLine[] {
  const a = before.split('\n')
  const b = after.split('\n')
  const m = a.length, n = b.length
  const dp: number[][] = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0))
  for (let i = m - 1; i >= 0; i -= 1) {
    for (let j = n - 1; j >= 0; j -= 1) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const out: DiffLine[] = []
  let i = 0, j = 0
  while (i < m && j < n) {
    if (a[i] === b[j]) { out.push({ kind: 'same', text: a[i] }); i += 1; j += 1 }
    else if (dp[i + 1][j] >= dp[i][j + 1]) { out.push({ kind: 'removed', text: a[i] }); i += 1 }
    else { out.push({ kind: 'added', text: b[j] }); j += 1 }
  }
  while (i < m) { out.push({ kind: 'removed', text: a[i] }); i += 1 }
  while (j < n) { out.push({ kind: 'added', text: b[j] }); j += 1 }
  return out
}

function normaliseStatement(value: string): string {
  return value.trim().toLowerCase().replace(/\s+/g, ' ')
}

interface RequirementChange {
  key: string
  before?: ExtractedRequirement
  after?: ExtractedRequirement
  kind: 'added' | 'removed' | 'status-changed' | 'unchanged'
}

function compareRequirements(before: ExtractedRequirement[], after: ExtractedRequirement[]): RequirementChange[] {
  const beforeMap = new Map(before.map((item) => [normaliseStatement(item.statement), item]))
  const afterMap = new Map(after.map((item) => [normaliseStatement(item.statement), item]))
  const keys = new Set([...beforeMap.keys(), ...afterMap.keys()])
  const results: RequirementChange[] = []
  for (const key of keys) {
    const beforeItem = beforeMap.get(key)
    const afterItem = afterMap.get(key)
    if (beforeItem && afterItem) {
      if (beforeItem.status === afterItem.status) results.push({ key, before: beforeItem, after: afterItem, kind: 'unchanged' })
      else results.push({ key, before: beforeItem, after: afterItem, kind: 'status-changed' })
    } else if (beforeItem) results.push({ key, before: beforeItem, kind: 'removed' })
    else if (afterItem) results.push({ key, after: afterItem, kind: 'added' })
  }
  const order: RequirementChange['kind'][] = ['added', 'removed', 'status-changed', 'unchanged']
  return results.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
}

export function ChangesTab({ projectId, chatId, runId, currentRun, runSummaries, versions }: Props) {
  const api = useApi()
  const [leftVersion, setLeftVersion] = useState<number | null>(versions.length > 1 ? versions[1].version : null)
  const [rightVersion, setRightVersion] = useState<number | null>(versions[0]?.version ?? null)
  const [compareRunId, setCompareRunId] = useState<string>('')
  const [compareRun, setCompareRun] = useState<AnalysisRun | null>(null)
  const [runLoading, setRunLoading] = useState(false)
  const [runError, setRunError] = useState('')

  useEffect(() => {
    if (!compareRunId) return
    let active = true
    api.getAnalysis(projectId, chatId, compareRunId)
      .then((value) => { if (active) { setCompareRun(value); setRunLoading(false); setRunError('') } })
      .catch((reason: Error) => { if (active) { setRunError(reason.message); setRunLoading(false) } })
    return () => { active = false }
  }, [api, projectId, chatId, compareRunId])

  const leftContent = versions.find((v) => v.version === leftVersion)?.content ?? ''
  const rightContent = versions.find((v) => v.version === rightVersion)?.content ?? ''
  const diff = useMemo(() => diffLines(leftContent, rightContent), [leftContent, rightContent])

  const requirementDiff = useMemo(() => {
    if (!compareRun) return [] as RequirementChange[]
    return compareRequirements(compareRun.response.requirements, currentRun.response.requirements)
      .filter((item) => item.kind !== 'unchanged')
  }, [compareRun, currentRun])

  const timeline = useMemo(() => {
    const events: { at: string; kind: 'run' | 'brief'; label: string; current?: boolean }[] = []
    for (const run of runSummaries) events.push({ at: run.created_at, kind: 'run', label: `Analysis: ${run.input_preview}`, current: run.id === runId })
    for (const version of versions) events.push({ at: version.created_at, kind: 'brief', label: `Brief v${version.version}` })
    return events.sort((a, b) => a.at.localeCompare(b.at))
  }, [runSummaries, versions, runId])

  const otherRuns = runSummaries.filter((item) => item.id !== runId)

  return (
    <section className="changes-tab" aria-label="Changes">
      <p className="changes-note">Full requirement tracking is coming to the backend. For now, compare brief versions and analysis runs below.</p>

      <section className="card">
        <header className="card-head"><h3><FileText size={14} aria-hidden /> Brief version diff</h3></header>
        {versions.length < 2 ? (
          <p className="muted-note">Save at least two brief versions to compare them.</p>
        ) : (
          <>
            <div className="diff-pickers">
              <label>
                <span>From</span>
                <select value={leftVersion ?? ''} onChange={(event) => setLeftVersion(event.target.value ? Number(event.target.value) : null)}>
                  {versions.map((version) => <option key={version.id} value={version.version}>v{version.version} · {new Date(version.created_at).toLocaleDateString()}</option>)}
                </select>
              </label>
              <ArrowRight size={14} aria-hidden className="diff-arrow" />
              <label>
                <span>To</span>
                <select value={rightVersion ?? ''} onChange={(event) => setRightVersion(event.target.value ? Number(event.target.value) : null)}>
                  {versions.map((version) => <option key={version.id} value={version.version}>v{version.version} · {new Date(version.created_at).toLocaleDateString()}</option>)}
                </select>
              </label>
              <span className="diff-stats muted-note">
                +{diff.filter((line) => line.kind === 'added').length} · −{diff.filter((line) => line.kind === 'removed').length}
              </span>
            </div>
            <pre className="diff-view" aria-label="Markdown diff">
              {diff.map((line, index) => (
                <div key={index} className={`diff-line diff-${line.kind}`}>
                  <span className="diff-sign">{line.kind === 'added' ? '+' : line.kind === 'removed' ? '−' : ' '}</span>
                  <span className="diff-text">{line.text || ' '}</span>
                </div>
              ))}
            </pre>
          </>
        )}
      </section>

      <section className="card">
        <header className="card-head"><h3><GitCompare size={14} aria-hidden /> Run compare <em className="best-effort">best-effort match</em></h3></header>
        {otherRuns.length === 0 ? (
          <p className="muted-note">Run another analysis in this conversation to compare them.</p>
        ) : (
          <>
            <label className="diff-pickers">
              <span>Compare current to</span>
              <select value={compareRunId} onChange={(event) => {
                const next = event.target.value
                setCompareRunId(next)
                if (!next) { setCompareRun(null); setRunError('') }
                else { setRunLoading(true); setRunError('') }
              }}>
                <option value="">Pick a run…</option>
                {otherRuns.map((item) => (
                  <option key={item.id} value={item.id}>
                    {new Date(item.created_at).toLocaleDateString()} · {item.input_preview}
                  </option>
                ))}
              </select>
            </label>
            {runLoading && <p role="status" className="ranking-state"><span className="button-spinner" /> Loading run…</p>}
            {runError && <div role="alert" className="message-banner error-banner">{runError}</div>}
            {compareRun && (
              requirementDiff.length === 0
                ? <p className="muted-note">No requirement changes between those two runs.</p>
                : (
                  <table className="compare-table">
                    <thead><tr><th>Change</th><th>Statement</th><th>Before</th><th>After</th></tr></thead>
                    <tbody>
                      {requirementDiff.map((item) => (
                        <tr key={item.key} className={`row-${item.kind}`}>
                          <td>
                            <span className={`change-tag change-${item.kind}`}>
                              {item.kind === 'added' ? <><Plus size={11} /> Added</>
                                : item.kind === 'removed' ? <><Minus size={11} /> Removed</>
                                : 'Status changed'}
                            </span>
                          </td>
                          <td>{(item.after ?? item.before)?.statement ?? '—'}</td>
                          <td>{item.before ? <StatusPill status={item.before.status} /> : <span className="muted-note">—</span>}</td>
                          <td>{item.after ? <StatusPill status={item.after.status} /> : <span className="muted-note">—</span>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )
            )}
          </>
        )}
      </section>

      <section className="card">
        <header className="card-head"><h3><History size={14} aria-hidden /> Timeline</h3></header>
        {timeline.length === 0 ? <p className="muted-note">No history yet.</p> : (
          <ol className="change-timeline">
            {timeline.map((event, index) => (
              <li key={`${event.kind}-${index}`} className={`change-event ${event.kind} ${event.current ? 'current' : ''}`}>
                <span className="change-dot" aria-hidden />
                <div>
                  <strong>{event.label}</strong>
                  <time>{new Date(event.at).toLocaleString()}</time>
                  {event.current && <em>current run</em>}
                </div>
              </li>
            ))}
          </ol>
        )}
      </section>
    </section>
  )
}

function StatusPill({ status }: { status: RequirementStatus }) {
  return <span className={`change-status change-status-${status}`}><span className={`status-dot status-dot-${status}`} />{status}</span>
}
