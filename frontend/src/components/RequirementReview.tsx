import { useEffect, useMemo, useRef, useState } from 'react'
import { CheckCircle2, HelpCircle, AlertTriangle, Layers } from 'lucide-react'
import type {
  AnalysisResponse, ExtractedRequirement, ExtractorResult, RequirementCategory,
  RequirementStatus, SourceEvidence,
} from '../types/api'

type ExtractorName = ExtractorResult['extractor']
const extractorLabels: Record<ExtractorName, string> = { gemini: 'LLM', spacy: 'NLP', regex: 'Regex' }
const extractorOrder: ExtractorName[] = ['gemini', 'spacy', 'regex']

type StatusKey = RequirementStatus | 'all'

const statuses: { key: RequirementStatus; title: string; description: string }[] = [
  { key: 'confirmed', title: 'Confirmed', description: 'Supported by the client request.' },
  { key: 'unclear', title: 'Vague', description: 'Mentioned, but the decision is unsettled.' },
  { key: 'missing', title: 'Missing', description: 'No source statement to confirm yet.' },
]

export const requirementStatusCopy: Record<StatusKey, { title: string; subtitle: string; short: string }> = {
  all: {
    title: 'All requirements',
    subtitle: 'Review all identified requirements and their supporting evidence in one place.',
    short: 'All',
  },
  confirmed: {
    title: 'Confirmed requirements',
    subtitle: 'Requirements explicitly supported by the original client request.',
    short: 'Confirmed',
  },
  unclear: {
    title: 'Vague requirements',
    subtitle: 'Requirements mentioned by the client that need further clarification.',
    short: 'Vague',
  },
  missing: {
    title: 'Missing requirements',
    subtitle: 'Important project details that have not been provided by the client.',
    short: 'Missing',
  },
}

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

interface Props {
  analysis: AnalysisResponse
  status?: StatusKey
  onStatusChange?: (status: StatusKey) => void
  initialStatus?: StatusKey
  showCategoryNav?: boolean
}

export function RequirementReview({ analysis, status, onStatusChange, initialStatus, showCategoryNav = true }: Props) {
  const [active, setActive] = useState<string | null>(null)
  const [internalStatus, setInternalStatus] = useState<StatusKey>(initialStatus ?? 'all')
  const statusFilter: StatusKey = status ?? internalStatus
  const setStatusFilter = (next: StatusKey) => {
    if (onStatusChange) onStatusChange(next)
    setInternalStatus(next)
  }
  const [categoryFilter, setCategoryFilter] = useState<'all' | RequirementCategory>('all')
  const [onlyAskable, setOnlyAskable] = useState(false)
  const [hiddenNotice, setHiddenNotice] = useState<RequirementStatus | null>(null)
  const findingRefs = useRef<Record<string, HTMLLIElement | null>>({})
  const findingsPaneRef = useRef<HTMLDivElement | null>(null)
  const requirementsById = useMemo(() => new Map(analysis.requirements.map((r) => [r.id, r])), [analysis.requirements])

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

  const statusTotals = useMemo(() => {
    const totals: Record<StatusKey, number> = { all: analysis.requirements.length, confirmed: 0, unclear: 0, missing: 0 }
    for (const r of analysis.requirements) totals[r.status] += 1
    return totals
  }, [analysis.requirements])

  const statusScoped = useMemo(
    () => analysis.requirements.filter((r) => statusFilter === 'all' || r.status === statusFilter),
    [analysis.requirements, statusFilter],
  )

  const filtered = useMemo(() => statusScoped.filter((requirement) => {
    if (categoryFilter !== 'all' && requirement.category !== categoryFilter) return false
    if (onlyAskable && !askableIds.has(requirement.id)) return false
    return true
  }), [statusScoped, categoryFilter, onlyAskable, askableIds])

  const secondaryFiltersOn = categoryFilter !== 'all' || onlyAskable

  useEffect(() => {
    if (!active) return
    if (!filtered.some((r) => r.id === active)) {
      setActive(null)
      return
    }
    const node = findingRefs.current[active]
    if (node) node.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active, filtered])

  useEffect(() => {
    if (findingsPaneRef.current) findingsPaneRef.current.scrollTop = 0
    setHiddenNotice(null)
  }, [statusFilter])

  function handleSegmentActivate(segment: Segment) {
    const firstId = segment.findingIds[0]
    if (!firstId) { setActive(null); return }
    if (filtered.some((r) => r.id === firstId)) {
      setActive(firstId)
      setHiddenNotice(null)
      return
    }
    const requirement = requirementsById.get(firstId)
    if (requirement) setHiddenNotice(requirement.status)
    setActive(firstId)
  }

  function revealHidden() {
    if (!hiddenNotice) return
    setStatusFilter(hiddenNotice)
    setCategoryFilter('all')
    setOnlyAskable(false)
    setHiddenNotice(null)
  }

  const resultsIndicator = (() => {
    const total = statusScoped.length
    const label = statusFilter === 'all' ? 'requirement' : requirementStatusCopy[statusFilter].short.toLowerCase()
    const plural = (n: number) => n === 1 ? '' : 's'
    if (secondaryFiltersOn) return `Showing ${filtered.length} of ${total} ${label} requirement${plural(total)}`
    return `Showing ${filtered.length} ${label} requirement${plural(filtered.length)}`
  })()

  return (
    <section className="requirement-review" aria-label="Requirement review">
      {showCategoryNav && (
        <nav className="rr-cat-nav" role="tablist" aria-label="Requirement status">
          {(['all', 'confirmed', 'unclear', 'missing'] as StatusKey[]).map((key) => {
            const info = requirementStatusCopy[key]
            const count = statusTotals[key]
            const selected = statusFilter === key
            const icon = key === 'confirmed' ? <CheckCircle2 size={16} aria-hidden /> : key === 'unclear' ? <HelpCircle size={16} aria-hidden /> : key === 'missing' ? <AlertTriangle size={16} aria-hidden /> : <Layers size={16} aria-hidden />
            return (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={selected}
                className={`rr-cat ${key} ${selected ? 'is-selected' : ''}`}
                onClick={() => setStatusFilter(key)}
              >
                <span className="rr-cat-icon">{icon}</span>
                <span className="rr-cat-body">
                  <span className="rr-cat-title">{info.short}</span>
                  <span className="rr-cat-count">{count}</span>
                </span>
                {selected && <span className="rr-cat-indicator" aria-hidden />}
              </button>
            )
          })}
        </nav>
      )}

      <div className="review-toolbar rr-secondary-toolbar">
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
        <span className="rr-results" aria-live="polite">{resultsIndicator}</span>
      </div>

      {hiddenNotice && (
        <div className="rr-hidden-notice" role="status">
          <span>That source quotation belongs to a {requirementStatusCopy[hiddenNotice].short.toLowerCase()} requirement hidden by the current filters.</span>
          <button type="button" onClick={revealHidden}>Show {requirementStatusCopy[hiddenNotice].short.toLowerCase()} requirements</button>
        </div>
      )}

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
                  onMouseEnter={() => handleSegmentActivate(segment)}
                  onMouseLeave={() => setActive(null)}
                  onClick={() => handleSegmentActivate(segment)}
                >
                  {segment.text}
                </mark>
              ))}
          </div>
        </article>

        <div className="findings-pane" ref={findingsPaneRef}>
          {filtered.length === 0 && (
            <div className="findings-empty">
              <h5>{statusScoped.length === 0 ? `No ${statusFilter === 'all' ? '' : requirementStatusCopy[statusFilter].short.toLowerCase() + ' '}requirements in this analysis.` : 'No findings match these filters.'}</h5>
              <p>{statusScoped.length === 0 ? 'Switch to another category to review other requirements.' : 'Change a secondary filter or clear it to see every finding in this category.'}</p>
            </div>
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
                        <VerificationLabel requirement={requirement} />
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

function VerificationLabel({ requirement }: { requirement: ExtractedRequirement }) {
  if (requirement.change_type === 'possible_change') {
    return <small className="verification-status">Possible scope change — review earlier client evidence</small>
  }
  const state = requirement.verification?.state
  const label = state === 'supported' ? 'Evidence checked'
    : state === 'contradicted' ? 'Conflicting evidence — review needed'
    : state === 'unsupported' ? 'Source support not found — review needed'
    : state === 'uncertain' ? 'Verification incomplete'
    : state === 'pending' ? 'Provisional extraction'
    : state === 'not_applicable' ? 'Suggested clarification'
    : 'Evidence not independently checked'
  return <small className="verification-status">{label}</small>
}

function segmentClass(segment: Segment, requirements: ExtractedRequirement[]): string {
  const first = requirements.find((item) => item.id === segment.findingIds[0])
  if (!first) return ''
  return `hl-${first.status === 'confirmed' ? 'confirmed' : first.status === 'unclear' ? 'unclear' : 'missing'}`
}

function titleCase(value: string): string {
  return value.replace(/\b\w/g, (character) => character.toUpperCase())
}
