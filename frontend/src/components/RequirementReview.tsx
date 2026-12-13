import { useEffect, useMemo, useRef, useState } from 'react'
import type {
  AnalysisResponse, ExtractedRequirement, ExtractorResult, RequirementCategory,
  RequirementStatus, SourceEvidence,
} from '../types/api'

type ExtractorName = ExtractorResult['extractor']
const extractorLabels: Record<ExtractorName, string> = { gemini: 'LLM', spacy: 'NLP', regex: 'Regex' }
const extractorOrder: ExtractorName[] = ['gemini', 'spacy', 'regex']

const statuses: { key: RequirementStatus; title: string; description: string }[] = [
  { key: 'confirmed', title: 'Confirmed', description: 'Supported by the client request.' },
  { key: 'unclear', title: 'Vague', description: 'Mentioned, but the decision is unsettled.' },
  { key: 'missing', title: 'Missing', description: 'No source statement to confirm yet.' },
]

const categoryOptions: ({ key: 'all' } | { key: RequirementCategory })[] = [
  { key: 'all' }, { key: 'deliverable' }, { key: 'feature' }, { key: 'constraint' },
  { key: 'deadline' }, { key: 'responsibility' }, { key: 'other' },
]

interface Segment { text: string; start: number; findingIds: string[] }

function buildSegments(text: string, requirements: ExtractedRequirement[], sourceId: string): Segment[] {
  interface Marker { offset: number; kind: 'open' | 'close'; id: string }
  const markers: Marker[] = []
  for (const requirement of requirements) {
    for (const item of requirement.evidence) {
      if (item.source_id !== sourceId) continue
      if (item.start < 0 || item.end > text.length || item.start >= item.end) continue
      if (text.slice(item.start, item.end) !== item.quote) continue
      markers.push({ offset: item.start, kind: 'open', id: requirement.id })
      markers.push({ offset: item.end, kind: 'close', id: requirement.id })
    }
  }
  const offsets = Array.from(new Set([0, text.length, ...markers.map((m) => m.offset)])).sort((a, b) => a - b)
  const active = new Set<string>()
  const segments: Segment[] = []
  for (let i = 0; i < offsets.length - 1; i += 1) {
    const start = offsets[i]
    const end = offsets[i + 1]
    for (const marker of markers.filter((m) => m.offset === start)) {
      if (marker.kind === 'open') active.add(marker.id)
      else active.delete(marker.id)
    }
    if (end > start) segments.push({ text: text.slice(start, end), start, findingIds: Array.from(active) })
  }
  return segments
}

function extractorsForRequirement(requirement: ExtractedRequirement, results: ExtractorResult[]): Set<ExtractorName> {
  const found = new Set<ExtractorName>()
  const evidenceSpans = requirement.evidence.filter((item) => item.start < item.end)
  for (const result of results) {
    for (const candidate of result.requirements) {
      if (candidate.id === requirement.id) { found.add(result.extractor); break }
      const normalisedA = candidate.statement.trim().toLowerCase()
      const normalisedB = requirement.statement.trim().toLowerCase()
      if (normalisedA && normalisedA === normalisedB) { found.add(result.extractor); break }
      const overlap = evidenceSpans.some((span) => candidate.evidence.some(
        (candidateSpan: SourceEvidence) => candidateSpan.source_id === span.source_id && Math.max(candidateSpan.start, span.start) < Math.min(candidateSpan.end, span.end),
      ))
      if (overlap) { found.add(result.extractor); break }
    }
  }
  return found
}

export function RequirementReview({ analysis, initialStatus }: { analysis: AnalysisResponse; initialStatus?: RequirementStatus }) {
  const [active, setActive] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<RequirementStatus | 'all'>(initialStatus ?? 'all')
  const [categoryFilter, setCategoryFilter] = useState<'all' | RequirementCategory>('all')
  const [onlyAskable, setOnlyAskable] = useState(false)
  const findingRefs = useRef<Record<string, HTMLLIElement | null>>({})

  const segments = useMemo(
    () => buildSegments(analysis.input.text, analysis.requirements, analysis.input.source_id),
    [analysis.input.text, analysis.input.source_id, analysis.requirements],
  )

  const extractorMap = useMemo(() => {
    const map = new Map<string, Set<ExtractorName>>()
    for (const requirement of analysis.requirements) {
      map.set(requirement.id, extractorsForRequirement(requirement, analysis.extractor_results))
    }
    return map
  }, [analysis.requirements, analysis.extractor_results])

  const askableIds = useMemo(() => {
    const ids = new Set<string>()
    for (const question of analysis.questions) {
      for (const requirementId of question.requirement_ids) ids.add(requirementId)
    }
    return ids
  }, [analysis.questions])

  const filtered = useMemo(() => analysis.requirements.filter((requirement) => {
    if (statusFilter !== 'all' && requirement.status !== statusFilter) return false
    if (categoryFilter !== 'all' && requirement.category !== categoryFilter) return false
    if (onlyAskable && !askableIds.has(requirement.id)) return false
    return true
  }), [analysis.requirements, statusFilter, categoryFilter, onlyAskable, askableIds])

  useEffect(() => {
    if (!active) return
    const node = findingRefs.current[active]
    if (node) node.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active])

  return (
    <section className="requirement-review" aria-label="Requirement review">
      <div className="review-toolbar">
        <div className="filter-group" role="group" aria-label="Filter by status">
          <button type="button" aria-pressed={statusFilter === 'all'} className={statusFilter === 'all' ? 'active' : ''} onClick={() => setStatusFilter('all')}>All</button>
          <button type="button" aria-pressed={statusFilter === 'confirmed'} className={`status-chip confirmed ${statusFilter === 'confirmed' ? 'active' : ''}`} onClick={() => setStatusFilter(statusFilter === 'confirmed' ? 'all' : 'confirmed')}>Confirmed</button>
          <button type="button" aria-pressed={statusFilter === 'unclear'} className={`status-chip unclear ${statusFilter === 'unclear' ? 'active' : ''}`} onClick={() => setStatusFilter(statusFilter === 'unclear' ? 'all' : 'unclear')}>Vague</button>
          <button type="button" aria-pressed={statusFilter === 'missing'} className={`status-chip missing ${statusFilter === 'missing' ? 'active' : ''}`} onClick={() => setStatusFilter(statusFilter === 'missing' ? 'all' : 'missing')}>Missing</button>
        </div>
        <label className="filter-select">
          <span className="sr-only">Category</span>
          <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value as typeof categoryFilter)}>
            {categoryOptions.map((option) => (
              <option key={option.key} value={option.key}>{option.key === 'all' ? 'All categories' : titleCase(option.key)}</option>
            ))}
          </select>
        </label>
        <label className="filter-toggle">
          <input type="checkbox" checked={onlyAskable} onChange={(event) => setOnlyAskable(event.target.checked)} />
          <span>Only things I need to ask about</span>
        </label>
      </div>

      <div className="review-split">
        <article className="source-pane">
          <header className="pane-head">
            <span>Original request</span>
            <small>{analysis.input.text.length} chars · highlights link to findings</small>
          </header>
          <div className="source-text">
            {segments.map((segment, index) => segment.findingIds.length === 0
              ? <span key={index}>{segment.text}</span>
              : (
                <mark
                  key={index}
                  data-active={segment.findingIds.includes(active ?? '') ? 'true' : undefined}
                  className={`source-mark ${segmentClass(segment, analysis.requirements)}`}
                  onMouseEnter={() => setActive(segment.findingIds[0] ?? null)}
                  onMouseLeave={() => setActive(null)}
                  onClick={() => setActive(segment.findingIds[0] ?? null)}
                >
                  {segment.text}
                </mark>
              ))}
          </div>
        </article>

        <div className="findings-pane">
          {filtered.length === 0 && (
            <div className="findings-empty"><h5>No findings match these filters.</h5><p>Change a filter or clear them to see every finding.</p></div>
          )}
          {statuses.map(({ key, title, description }) => {
            const items = filtered.filter((requirement) => requirement.status === key)
            if (items.length === 0) return null
            return (
              <section key={key} className={`finding-group ${key}`} aria-label={`${title} requirements`}>
                <div className="finding-group-row">
                  <span className={`status-dot status-dot-${key}`} aria-hidden />
                  <span className="finding-group-title">{title}</span>
                  <span className="finding-group-count">{items.length}</span>
                  <span className="finding-group-desc">{description}</span>
                </div>
                <ul className="finding-list">
                  {items.map((requirement) => {
                    const matched = extractorMap.get(requirement.id) ?? new Set<ExtractorName>()
                    const isActive = active === requirement.id
                    return (
                      <li
                        key={requirement.id}
                        ref={(node) => { findingRefs.current[requirement.id] = node }}
                        className={`finding-card ${isActive ? 'active' : ''}`}
                        onMouseEnter={() => setActive(requirement.id)}
                        onMouseLeave={() => setActive(null)}
                        onFocus={() => setActive(requirement.id)}
                        tabIndex={0}
                      >
                        <div className="finding-top">
                          <span className={`category-chip category-${requirement.category}`}>{titleCase(requirement.category)}</span>
                          <ExtractorDots matched={matched} />
                        </div>
                        <p className="finding-statement">{requirement.statement}</p>
                        <ConfidenceBar value={requirement.confidence} />
                        {requirement.evidence.length > 0 ? (
                          <div className="evidence-list">
                            {requirement.evidence.map((evidence, index) => (
                              <blockquote key={`${requirement.id}-${index}`}>“{evidence.quote}”</blockquote>
                            ))}
                          </div>
                        ) : <p className="no-evidence">Not mentioned by the client.</p>}
                      </li>
                    )
                  })}
                </ul>
              </section>
            )
          })}
        </div>
      </div>
    </section>
  )
}

function ExtractorDots({ matched }: { matched: Set<ExtractorName> }) {
  const agreed = matched.size
  return (
    <div className="extractor-dots" aria-label={`Found by ${agreed} of 3 extractors`}>
      {extractorOrder.map((name) => (
        <span
          key={name}
          className={`extractor-dot ${matched.has(name) ? 'on' : 'off'}`}
          title={`${extractorLabels[name]}: ${matched.has(name) ? 'matched' : 'not matched'}`}
        >{extractorLabels[name]}</span>
      ))}
      {agreed === 3 && <span className="agreement-pill">All agree</span>}
    </div>
  )
}

function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)))
  return (
    <div className="confidence-bar" aria-label={`${pct}% confidence`}>
      <div className="confidence-track"><div className="confidence-fill" style={{ width: `${pct}%` }} /></div>
      <small>{pct}% confidence</small>
    </div>
  )
}

function segmentClass(segment: Segment, requirements: ExtractedRequirement[]): string {
  const first = requirements.find((item) => item.id === segment.findingIds[0])
  if (!first) return ''
  return `hl-${first.status === 'confirmed' ? 'confirmed' : first.status === 'unclear' ? 'unclear' : 'missing'}`
}

function titleCase(value: string): string {
  return value.replace(/\b\w/g, (character) => character.toUpperCase())
}
