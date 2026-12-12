import type { AnalysisResponse, RequirementStatus, SourceEvidence } from '../types/api'

const statuses: { key: RequirementStatus; title: string }[] = [
  { key: 'confirmed', title: 'Confirmed' },
  { key: 'unclear', title: 'Needs clarification' },
  { key: 'missing', title: 'Not specified' },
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
      <details className="source-fold">
        <summary>Original request · with cited phrases highlighted</summary>
        <div className="source-text">{segments.map((segment, index) => segment.highlighted ? <mark key={index}>{segment.text}</mark> : <span key={index}>{segment.text}</span>)}</div>
      </details>

      <div className="findings-column">
        {analysis.requirements.length === 0 && <div className="findings-empty"><h5>No requirements extracted</h5><p>Review the analysis warnings and try a more detailed request.</p></div>}
        {statuses.map(({ key, title }) => {
          const items = analysis.requirements.filter((item) => item.status === key)
          if (items.length === 0) return null
          return (
            <section key={key} className={`finding-group ${key}`} aria-label={`${title} requirements`}>
              <div className="finding-group-row"><span className={`status-dot status-dot-${key}`} aria-hidden="true" /><span className="finding-group-title">{title}</span><span className="finding-group-count">{items.length}</span></div>
              <ul className="finding-list">{items.map((item) => (
                <li key={item.id} className="finding-row">
                  <span className={`status-dot status-dot-${key}`} aria-hidden="true" />
                  <div className="finding-row-body">
                    <p className="finding-statement">{item.statement}</p>
                    <div className="finding-meta"><span>{item.category}</span><span>·</span><span>{Math.round(item.confidence * 100)}% confidence</span></div>
                    {item.evidence.length > 0 ? <div className="evidence-list">{item.evidence.map((evidence, index) => <blockquote key={`${item.id}-${index}`}>“{evidence.quote}”</blockquote>)}</div> : <p className="no-evidence">Not stated in the request</p>}
                  </div>
                </li>
              ))}</ul>
            </section>
          )
        })}
      </div>
    </section>
  )
}
