import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { technologyPresets, type TechnologyPreset } from '../lib/technologyPresets'
import type { TechnologyStackCandidate } from '../types/api'
import type { TechnologyRecommendationResult } from '../types/engines'

interface Props { projectId: string; chatId: string; runId: string; candidates: TechnologyStackCandidate[] }

export function StackPanel({ projectId, chatId, runId, candidates }: Props) {
  const [preset, setPreset] = useState<TechnologyPreset>('balanced')
  const [result, setResult] = useState<TechnologyRecommendationResult | null>(null)
  const [loading, setLoading] = useState(candidates.length > 0)
  const [error, setError] = useState('')
  const sequence = useRef(0)

  useEffect(() => {
    if (candidates.length === 0) return
    const current = ++sequence.current
    api.rerankTechnology(projectId, chatId, runId, technologyPresets.balanced)
      .then((ranking) => { if (sequence.current === current) setResult(ranking) })
      .catch((reason: Error) => { if (sequence.current === current) setError(reason.message) })
      .finally(() => { if (sequence.current === current) setLoading(false) })
    return () => { sequence.current += 1 }
  }, [projectId, chatId, runId, candidates.length])

  async function changePreset(next: TechnologyPreset) {
    setPreset(next); setResult(null); setError(''); setLoading(true)
    const current = ++sequence.current
    try {
      const ranking = await api.rerankTechnology(projectId, chatId, runId, technologyPresets[next])
      if (sequence.current === current) setResult(ranking)
    } catch (reason) { if (sequence.current === current) setError((reason as Error).message) }
    finally { if (sequence.current === current) setLoading(false) }
  }

  const shown = result?.ranked_candidates ?? [...candidates].sort((a, b) => (b.score ?? -1) - (a.score ?? -1))

  return <section className="delivery-panel stack-panel" aria-label="Technology recommendations">
    {candidates.length === 0 ? <div className="delivery-empty"><strong>No stack candidates in this analysis</strong><p>The request may need more technical detail before stack options can be compared.</p></div> : <>
      <div className="ranking-controls">
        <span className="ranking-label">Ranked by fit</span>
        <div className="preset-buttons" role="group" aria-label="Technology ranking focus">{(['balanced', 'speed', 'scale'] as TechnologyPreset[]).map((name) => <button key={name} type="button" aria-pressed={preset === name} disabled={loading} onClick={() => void changePreset(name)}>{name === 'balanced' ? 'Balanced' : name === 'speed' ? 'Fast delivery' : 'Scalability'}</button>)}</div>
      </div>
      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating stack ranking…</p>}
      {error && <p role="alert" className="message-banner error-banner">Stack ranking unavailable: {error}. Saved candidates are shown.</p>}
      {result?.warnings.map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}
      <ul className="stack-list">{shown.map((candidate, index) => <li key={candidate.id} className="stack-row">
        <div className="stack-row-head">
          <span className="stack-row-title">{index + 1}. {candidate.name}</span>
          <span className="score-pill">{candidate.score === null ? '—' : `${Math.round(candidate.score)} / 100`}</span>
        </div>
        <p className="stack-row-rationale">{candidate.rationale}</p>
        <div className="stack-components">{candidate.components.map((component, componentIndex) => <span key={`${component.role}-${component.name}-${componentIndex}`}><em>{component.role}:</em> {component.name}</span>)}</div>
        <div className="stack-details">
          <div><strong>Advantages</strong>{candidate.advantages.length ? <ul>{candidate.advantages.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul> : <p>None listed.</p>}</div>
          <div><strong>Tradeoffs</strong>{candidate.tradeoffs.length ? <ul>{candidate.tradeoffs.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul> : <p>None listed.</p>}</div>
        </div>
        {candidate.compatibility_warnings.length > 0 && <div className="stack-warning"><strong>Check compatibility</strong><ul>{candidate.compatibility_warnings.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul></div>}
      </li>)}</ul>
    </>}
  </section>
}
