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
    <div className="delivery-heading"><div><span className="section-kicker">SOFTWARE OPTIONS</span><h4>Stack recommendations</h4><p>Compare suitable technology options against project constraints. These are recommendations, not confirmed client decisions.</p></div><span className="question-count">{shown.length} {shown.length === 1 ? 'option' : 'options'}</span></div>
    {candidates.length === 0 ? <div className="delivery-empty"><strong>No stack candidates in this analysis</strong><p>The request may need more technical detail before stack options can be compared.</p></div> : <>
      <div className="ranking-controls stack-controls"><div><strong>Recommendation focus</strong><p>Scores update from the saved candidates without another AI analysis.</p></div><div className="preset-buttons" role="group" aria-label="Technology ranking focus">{(['balanced', 'speed', 'scale'] as TechnologyPreset[]).map((name) => <button key={name} type="button" aria-pressed={preset === name} disabled={loading} onClick={() => void changePreset(name)}>{name === 'balanced' ? 'Balanced' : name === 'speed' ? 'Fast delivery' : 'Scalability'}</button>)}</div></div>
      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating stack ranking…</p>}
      {error && <p role="alert" className="message-banner error-banner">Stack ranking unavailable: {error}. Saved candidates are shown.</p>}
      {result?.warnings.map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}
      <div className="stack-list">{shown.map((candidate, index) => <article key={candidate.id} className={`stack-card ${index === 0 ? 'top' : ''}`}><div className="stack-head"><div><span className="stack-rank">{index === 0 ? 'TOP MATCH' : `OPTION ${String(index + 1).padStart(2, '0')}`}</span><h5>{candidate.name}</h5><p>{candidate.rationale}</p></div><div className="stack-score"><strong>{candidate.score === null ? '—' : Math.round(candidate.score)}</strong><small>{candidate.score === null ? 'Unranked' : 'Fit score / 100'}</small></div></div><div className="stack-components">{candidate.components.map((component, componentIndex) => <div key={`${component.role}-${component.name}-${componentIndex}`}><span>{component.role}</span><strong>{component.name}</strong></div>)}</div><div className="stack-details"><div><strong>Advantages</strong>{candidate.advantages.length ? <ul>{candidate.advantages.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul> : <p>None listed.</p>}</div><div><strong>Tradeoffs</strong>{candidate.tradeoffs.length ? <ul>{candidate.tradeoffs.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul> : <p>None listed.</p>}</div></div>{candidate.compatibility_warnings.length > 0 && <div className="stack-warning"><strong>Check compatibility</strong><ul>{candidate.compatibility_warnings.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul></div>}</article>)}</div>
    </>}
  </section>
}
