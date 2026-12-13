import { useEffect, useMemo, useState } from 'react'
import { History, Plus, Minus, GitCompare } from 'lucide-react'
import { useApi } from '../lib/hooks'
import type { AnalysisRun, AnalysisRunSummary, ExtractedRequirement, RequirementStatus } from '../types/api'

interface Props {
  projectId: string
  chatId: string
  runId: string
  currentRun: AnalysisRun
  runSummaries: AnalysisRunSummary[]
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

export function ChangesTab({ projectId, chatId, runId, currentRun, runSummaries }: Props) {
  const api = useApi()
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

  const requirementDiff = useMemo(() => {
    if (!compareRun) return [] as RequirementChange[]
    return compareRequirements(compareRun.response.requirements, currentRun.response.requirements)
      .filter((item) => item.kind !== 'unchanged')
  }, [compareRun, currentRun])

  const timeline = useMemo(() => {
    const events: { at: string; kind: 'run'; label: string; current?: boolean }[] = []
    for (const run of runSummaries) events.push({ at: run.created_at, kind: 'run', label: `Analysis: ${run.input_preview}`, current: run.id === runId })
    return events.sort((a, b) => a.at.localeCompare(b.at))
  }, [runSummaries, runId])

  const otherRuns = runSummaries.filter((item) => item.id !== runId)

  return (
    <section className="changes-tab" aria-label="Changes">
      <p className="changes-note">Compare requirements across analysis runs in this conversation and review run history below.</p>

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
