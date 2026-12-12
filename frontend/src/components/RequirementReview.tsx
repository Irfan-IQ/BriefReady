import type { AnalysisResponse, RequirementStatus, SourceEvidence } from '../types/api'

const statuses: { key: RequirementStatus; title: string; description: string }[] = [
  { key: 'confirmed', title: 'Confirmed', description: 'Supported by the client request' },
  { key: 'unclear', title: 'Needs clarification', description: 'Mentioned, but the decision is unclear' },
  { key: 'missing', title: 'Not specified', description: 'No source statement to confirm yet' },
]

function sourceSegments(text: string, evidence: SourceEvidence[], sourceId: string) {
  const ranges = evidence
    .filter((item) => item.source_id === sourceId && item.start >= 0 && item.end <= text.length && item.start < item.end && text.slice(item.start, item.end) === item.quote)
    .map((item) => ({ start: item.start, end: item.end }))
    .sort((a, b) => a.start - b.start)

  const merged: { start: number; end: number }[] = []
  for (const range of ranges) {
    const last = merged[merged.length - 1]
    if (last && range.start <= last.end) last.end = Math.max(last.end, range.end)
    else merged.push({ ...range })
  }

  const segments: { text: string; highlighted: boolean }[] = []
  let cursor = 0
  for (const range of merged) {
    if (range.start > cursor) segments.push({ text: text.slice(cursor, range.start), highlighted: false })
    segments.push({ text: text.slice(range.start, range.end), highlighted: true })
    cursor = range.end
  }
  if (cursor < text.length || segments.length === 0) segments.push({ text: text.slice(cursor), highlighted: false })
  return segments
}

export function RequirementReview({ analysis }: { analysis: AnalysisResponse }) {
  const allEvidence = analysis.requirements.flatMap((item) => item.evidence)
  const segments = sourceSegments(analysis.input.text, allEvidence, analysis.input.source_id)

  return (
    <section aria-label="Requirement review" className="requirement-review">
      <div className="review-intro">
        <div>
          <span className="section-kicker">SOURCE TO FINDING</span>
          <h4>Requirements, with the evidence beside them.</h4>
        </div>
        <p>Highlighted passages are cited by the findings. Unstated decisions have no source quote.</p>
      </div>

      <div className="review-grid">
        <article className="source-panel">
          <div className="panel-heading"><span className="panel-icon" aria-hidden="true">“</span><div><h5>Original client request</h5><p>Preserved exactly as submitted</p></div></div>
          <div className="source-text">{segments.map((segment, index) => segment.highlighted ? <mark key={index}>{segment.text}</mark> : <span key={index}>{segment.text}</span>)}</div>
          <p className="source-note">Purple highlights mark phrases cited in the analysis.</p>
        </article>

        <div className="findings-column">
          {analysis.requirements.length === 0 && <div className="findings-empty"><h5>No requirements extracted</h5><p>Review the analysis warnings and try a more detailed request.</p></div>}
          {statuses.map(({ key, title, description }) => {
            const items = analysis.requirements.filter((item) => item.status === key)
            return (
              <section key={key} className={`finding-group ${key}`} aria-label={`${title} requirements`}>
                <div className="finding-group-heading"><span className="status-symbol" aria-hidden="true">{key === 'confirmed' ? '✓' : key === 'unclear' ? '?' : '·'}</span><div><h5>{title} <span>{items.length}</span></h5><p>{description}</p></div></div>
                {items.length === 0 ? <p className="finding-empty">No {key === 'missing' ? 'unstated decisions' : key === 'unclear' ? 'unclear findings' : 'confirmed findings'} in this analysis.</p> : (
                  <ul className="finding-list">{items.map((item) => (
                    <li key={item.id} className="finding-card">
                      <div className="finding-topline"><span>{item.category}</span><span>{Math.round(item.confidence * 100)}% confidence</span></div>
                      <p className="finding-statement">{item.statement}</p>
                      {item.evidence.length > 0 ? <div className="evidence-list"><span className="evidence-label">FROM THE REQUEST</span>{item.evidence.map((evidence, index) => <blockquote key={`${item.id}-${index}`}>“{evidence.quote}”</blockquote>)}</div> : <p className="no-evidence">No source phrase — this decision was not stated.</p>}
                    </li>
                  ))}</ul>
                )}
              </section>
            )
          })}
        </div>
      </div>
    </section>
  )
}
