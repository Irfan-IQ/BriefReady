import { useEffect, useRef, useState } from 'react'
import { Sparkles, Trophy } from 'lucide-react'
import { useApi } from '../lib/hooks'
import { technologyPresets, type TechnologyPreset } from '../lib/technologyPresets'
import type { TechnologyStackCandidate } from '../types/api'
import type { TechnologyRecommendationResult } from '../types/engines'

interface Props {
  projectId: string
  chatId: string
  runId: string
  candidates: TechnologyStackCandidate[]
}

const presetLabels: Record<TechnologyPreset, string> = {
  balanced: 'Balanced',
  speed: 'Fast delivery',
  scale: 'Scalability',
  budget: 'Budget-friendly',
}

const criterionLabels: Record<string, string> = {
  dev_speed: 'Dev speed',
  deployment_simplicity: 'Deployment',
  scalability: 'Scalability',
  cost_efficiency: 'Cost',
  maintainability: 'Maintainability',
  team_familiarity: 'Team familiarity',
}

export function StackPanel({ projectId, chatId, runId, candidates }: Props) {
  const api = useApi()
  const [preset, setPreset] = useState<TechnologyPreset>('balanced')
  const [result, setResult] = useState<TechnologyRecommendationResult | null>(null)
  const [loading, setLoading] = useState(candidates.length > 0)
  const [error, setError] = useState('')
  const sequence = useRef(0)

  useEffect(() => {
    if (candidates.length === 0) return
    const current = ++sequence.current
    api.rerankTechnology(projectId, chatId, runId, technologyPresets.balanced)
      .then((ranking) => { if (sequence.current === current) { setResult(ranking); setLoading(false) } })
      .catch((reason: Error) => { if (sequence.current === current) { setError(reason.message); setLoading(false) } })
    return () => { sequence.current += 1 }
  }, [api, projectId, chatId, runId, candidates.length])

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

  if (candidates.length === 0) {
    return (
      <section className="delivery-panel stack-panel" aria-label="Technology recommendations">
        <div className="delivery-empty"><strong>No stack candidates in this analysis.</strong><p>The request may need more technical detail before stack options can be compared.</p></div>
      </section>
    )
  }

  return (
    <section className="delivery-panel stack-panel" aria-label="Technology recommendations">
      <div className="stack-controls">
        <div className="ranking-focus">
          <Sparkles size={13} className="ranking-icon" aria-hidden />
          <span className="ranking-label">Priority</span>
          <div className="segmented" role="radiogroup" aria-label="Technology focus">
            {(Object.keys(technologyPresets) as TechnologyPreset[]).map((name) => (
              <button
                key={name}
                type="button"
                role="radio"
                aria-checked={preset === name}
                disabled={loading}
                className={preset === name ? 'active' : ''}
                onClick={() => void changePreset(name)}
              >{presetLabels[name]}</button>
            ))}
          </div>
        </div>
        <span className="muted-note">Recommendations, not client decisions.</span>
      </div>

      {loading && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating stack ranking…</p>}
      {error && <p role="alert" className="message-banner error-banner">Stack ranking unavailable: {error}. Saved candidates are shown.</p>}
      {result?.warnings.map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}

      <ul className="stack-list">{shown.map((candidate, index) => {
        const top = index === 0
        return (
          <li key={candidate.id} className={`stack-card-v2 ${top ? 'top' : ''}`} style={{ order: index }}>
            <header className="stack-card-head">
              <div className="stack-card-title">
                {top && <span className="stack-top-badge"><Trophy size={13} /> Best match</span>}
                <h5>{candidate.name}</h5>
                <span className={`source-badge source-${candidate.source}`}>{candidate.source === 'rule' ? 'Rule-based' : 'AI'}</span>
              </div>
              <div className="stack-score-pill">
                <strong>{candidate.score === null ? '—' : Math.round(candidate.score)}</strong>
                <small>/ 100</small>
              </div>
            </header>
            <p className="stack-rationale">{candidate.rationale}</p>

            {candidate.components.length > 0 && (
              <div className="stack-components-v2">
                {candidate.components.map((component, componentIndex) => (
                  <div key={`${component.role}-${componentIndex}`}>
                    <span>{component.role}</span>
                    <strong>{component.name}</strong>
                  </div>
                ))}
              </div>
            )}

            <div className="stack-details-v2">
              <div>
                <strong>Advantages</strong>
                {candidate.advantages.length ? <ul>{candidate.advantages.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p className="muted-note">None listed.</p>}
              </div>
              <div>
                <strong>Tradeoffs</strong>
                {candidate.tradeoffs.length ? <ul>{candidate.tradeoffs.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p className="muted-note">None listed.</p>}
              </div>
            </div>

            {Object.keys(candidate.criterion_scores).length > 0 && (
              <div className="criterion-bars small" aria-label="Criterion breakdown">
                {Object.entries(candidate.criterion_scores).map(([key, value]) => (
                  <div key={key} className="criterion-bar">
                    <span>{criterionLabels[key] ?? key}</span>
                    <div className="criterion-track"><div className="criterion-fill" style={{ width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` }} /></div>
                    <small>{Math.round(Math.max(0, Math.min(1, value)) * 100)}</small>
                  </div>
                ))}
              </div>
            )}

            {candidate.compatibility_warnings.length > 0 && (
              <div className="stack-warning"><strong>Check compatibility</strong><ul>{candidate.compatibility_warnings.map((item, index) => <li key={index}>{item}</li>)}</ul></div>
            )}
          </li>
        )
      })}</ul>
    </section>
  )
}
