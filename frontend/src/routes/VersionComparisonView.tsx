import { useMemo, useState } from 'react'
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CircleHelp,
  Crosshair,
  GitFork,
  List,
  Network,
  ZoomIn,
  ZoomOut,
} from 'lucide-react'
import type {
  VersionComparison,
  VersionGraphEdge,
  VersionGraphNode,
  VersionRequirementChange,
} from '../types/projectVersions'
import { filterVersionGraph, type VersionGraphFilter } from '../lib/projectVersionUtils'
import { RequirementDrawer } from '../components/version-tracker/RequirementDrawer'

const labels: Record<string, string> = {
  common: 'Unchanged',
  modified: 'Modified',
  clarified: 'Clarified',
  added: 'Added',
  removed: 'Removed',
  superseded: 'Superseded',
  rejected: 'Rejected',
  uncertain: 'Uncertain',
  contradicts: 'Contradiction',
  potential_conflict: 'Potential conflict',
  supersedes: 'Supersedes',
  uncertain_match: 'Uncertain match',
}

export function VersionComparisonView({
  comparison,
  baseNumber,
  targetNumber,
}: {
  comparison: VersionComparison
  baseNumber: number
  targetNumber: number
}) {
  const [filter, setFilter] = useState<VersionGraphFilter>('changes')
  const [graphMode, setGraphMode] = useState<'graph' | 'list'>('graph')
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null)
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null)
  const [scale, setScale] = useState(1)
  const [visibleCount, setVisibleCount] = useState(24)
  const [detailFilter, setDetailFilter] = useState('all')
  const [selectedStableId, setSelectedStableId] = useState<string | null>(null)

  const graph = comparison.graph
  const edgeById = useMemo(() => new Map((graph?.edges ?? []).map((edge) => [edge.id, edge])), [graph])
  const nodeById = useMemo(() => new Map((graph?.nodes ?? []).map((node) => [node.id, node])), [graph])
  const filteredGraph = useMemo(
    () => (graph ? filterVersionGraph(graph, comparison.conflicts, filter) : { nodes: [], edges: [] }),
    [comparison.conflicts, filter, graph],
  )
  const visibleEdges = filteredGraph.edges
  const allRelevantNodes = filteredGraph.nodes
  const visibleNodes = useMemo(() => allRelevantNodes.slice(0, visibleCount), [allRelevantNodes, visibleCount])
  const visibleNodeIds = useMemo(() => new Set(visibleNodes.map((node) => node.id)), [visibleNodes])
  const edges = useMemo(
    () => visibleEdges.filter((edge) => visibleNodeIds.has(edge.source) && visibleNodeIds.has(edge.target)),
    [visibleEdges, visibleNodeIds],
  )
  const leftNodes = useMemo(
    () => visibleNodes.filter((node) => node.version_id === comparison.base_version_id),
    [visibleNodes, comparison.base_version_id],
  )
  const rightNodes = useMemo(
    () => visibleNodes.filter((node) => node.version_id === comparison.target_version_id),
    [visibleNodes, comparison.target_version_id],
  )
  const maxRows = Math.max(leftNodes.length, rightNodes.length, 1)

  const selected = selectedNode ? nodeById.get(selectedNode) : null
  const selectedRelation = selectedEdge
    ? edgeById.get(selectedEdge)
    : selected
      ? graph?.edges.find((edge) => edge.source === selected.id || edge.target === selected.id)
      : undefined

  const activeNodeIds = useMemo(() => {
    const focus = hoveredNodeId || selectedNode
    if (focus) {
      const ids = new Set<string>([focus])
      for (const edge of edges) {
        if (edge.source === focus) ids.add(edge.target)
        if (edge.target === focus) ids.add(edge.source)
      }
      return ids
    }
    if (selectedRelation) {
      return new Set([selectedRelation.source, selectedRelation.target])
    }
    return null
  }, [hoveredNodeId, selectedNode, selectedRelation, edges])

  const changes = useMemo(
    () => comparison.changes.filter((change) => detailFilter === 'all' || change.change_type === detailFilter),
    [comparison.changes, detailFilter],
  )
  const unresolved = useMemo(
    () =>
      comparison.conflicts.filter(
        (conflict) => conflict.classification === 'unresolved' || conflict.classification === 'uncertain',
      ),
    [comparison.conflicts],
  )

  function focusConflict(id: string, stableId: string) {
    setFilter('contradictions')
    setGraphMode('graph')
    const edge = graph?.edges.find((item) => item.id === id)
    const node = graph?.nodes.find((item) => item.stable_requirement_id === stableId)
    setSelectedEdge(edge?.id ?? null)
    setSelectedNode(edge ? null : node?.id ?? null)
    setSelectedStableId(stableId)
    document.getElementById('pv-evolution')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  function selectNode(node: VersionGraphNode) {
    setSelectedNode(node.id)
    setSelectedStableId(node.stable_requirement_id)
    const edge = graph?.edges.find((item) => item.source === node.id || item.target === node.id)
    setSelectedEdge(edge?.id ?? null)
  }

  function selectEdge(edge: VersionGraphEdge) {
    setSelectedEdge(edge.id)
    setSelectedNode(null)
    const target = nodeById.get(edge.target) ?? nodeById.get(edge.source)
    if (target) setSelectedStableId(target.stable_requirement_id)
  }

  function focusSelectedNode() {
    if (!selectedNode) return
    const el = document.querySelector(`[data-node-id="${selectedNode}"]`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' })
  }

  return (
    <div className="pv-comparison-content">
      <section className="pv-conflicts" aria-labelledby="pv-conflicts-title">
        <div className="pv-section-heading">
          <div>
            <span className="pv-section-icon alert">
              <AlertCircle size={17} />
            </span>
            <div>
              <h3 id="pv-conflicts-title">Contradictions</h3>
              <p>Potential conflicts identified in this comparison.</p>
            </div>
          </div>
          <span className={`pv-conflict-count ${comparison.summary.unresolved_conflicts ? 'has-conflicts' : ''}`}>
            {comparison.summary.unresolved_conflicts} unresolved
            {unresolved.some((conflict) => conflict.classification === 'uncertain')
              ? ` · ${unresolved.filter((conflict) => conflict.classification === 'uncertain').length} uncertain`
              : ''}
          </span>
        </div>

        {unresolved.length === 0 && comparison.summary.unresolved_conflicts === 0 ? (
          <div className="pv-no-conflicts">
            <CheckCircle2 size={18} />
            <span>
              <strong>No unresolved contradictions in this comparison.</strong>
              <small>
                Backend classified{' '}
                {comparison.conflicts.length
                  ? 'the reported conflicts as resolved or intentional revisions.'
                  : 'no unresolved conflicts.'}
              </small>
            </span>
          </div>
        ) : unresolved.length === 0 ? (
          <div className="pv-warning" role="status">
            The summary reports unresolved conflicts, but no conflict details were returned.
          </div>
        ) : (
          <div className="pv-conflict-list">
            {unresolved.map((conflict) => {
              const base = comparison.changes
                .flatMap((change) => [change.base, change.target])
                .find((item) => item?.stable_id === conflict.related_requirement_id)
              const target = comparison.changes
                .flatMap((change) => [change.base, change.target])
                .find((item) => item?.stable_id === conflict.target_requirement_id)
              const edge = graph?.edges.find(
                (item) =>
                  (item.relationship === 'contradicts' || item.relationship === 'potential_conflict') &&
                  (item.source.includes(conflict.related_requirement_id) ||
                    item.target.includes(conflict.target_requirement_id)),
              )
              const evidence = conflict.evidence.filter((item) => item.quote).map((item) => item.quote!)
              return (
                <article className="pv-conflict-card" key={conflict.id}>
                  <div className="pv-conflict-title">
                    <span>Potential contradiction</span>
                    {conflict.classification === 'uncertain' && (
                      <span className="pv-uncertain-tag">
                        <CircleHelp size={12} /> Uncertain
                      </span>
                    )}
                  </div>
                  <div className="pv-conflict-pair">
                    <blockquote>
                      <small>Version {baseNumber}</small>
                      <p>{base?.statement ?? 'Requirement wording unavailable.'}</p>
                      {(base?.evidence?.[0]?.quote || evidence[0]) && (
                        <cite>“{base?.evidence?.[0]?.quote ?? evidence[0]}”</cite>
                      )}
                    </blockquote>
                    <span className="pv-conflict-mark" aria-hidden="true">↔</span>
                    <blockquote>
                      <small>Version {targetNumber}</small>
                      <p>{target?.statement ?? 'Requirement wording unavailable.'}</p>
                      {(target?.evidence?.[0]?.quote || evidence[1] || evidence[0]) && (
                        <cite>“{target?.evidence?.[0]?.quote ?? evidence[1] ?? evidence[0]}”</cite>
                      )}
                    </blockquote>
                  </div>
                  <p className="pv-conflict-explanation">{conflict.explanation}</p>
                  <div className="pv-conflict-foot">
                    <span>
                      {conflict.source === 'semantic'
                        ? 'Semantic review'
                        : conflict.source === 'ledger'
                          ? 'Requirement ledger'
                          : 'Revision review'}{' '}
                      · {conflict.review_recommended ? 'Review recommended' : 'Backend identified'}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        edge
                          ? focusConflict(edge.id, conflict.target_requirement_id)
                          : focusConflict(conflict.id, conflict.target_requirement_id)
                      }
                    >
                      View in graph
                    </button>
                  </div>
                </article>
              )
            })}
          </div>
        )}
      </section>

      <section className="pv-graph-panel" id="pv-evolution" aria-labelledby="pv-evolution-title">
        <div className="pv-section-heading pv-graph-heading">
          <div>
            <span className="pv-section-icon graph">
              <GitFork size={17} />
            </span>
            <div>
              <h3 id="pv-evolution-title">Requirement relationships</h3>
              <p>Inspect how requirements connect and change between the selected versions.</p>
            </div>
          </div>
          <div className="pv-graph-tools">
            <button
              type="button"
              className={graphMode === 'graph' ? 'active' : ''}
              title="Graph view"
              aria-label="Graph view"
              aria-pressed={graphMode === 'graph'}
              onClick={() => setGraphMode('graph')}
            >
              <Network size={14} />
            </button>
            <button
              type="button"
              className={graphMode === 'list' ? 'active' : ''}
              title="List view"
              aria-label="List view"
              aria-pressed={graphMode === 'list'}
              onClick={() => setGraphMode('list')}
            >
              <List size={14} />
            </button>
            {graphMode === 'graph' && (
              <>
                <button
                  type="button"
                  title="Zoom out"
                  aria-label="Zoom out"
                  onClick={() => setScale((value) => Math.max(0.7, value - 0.1))}
                >
                  <ZoomOut size={15} />
                </button>
                <span>{Math.round(scale * 100)}%</span>
                <button
                  type="button"
                  title="Zoom in"
                  aria-label="Zoom in"
                  onClick={() => setScale((value) => Math.min(1.4, value + 0.1))}
                >
                  <ZoomIn size={15} />
                </button>
                <button type="button" title="Reset view" onClick={() => setScale(1)}>
                  Fit
                </button>
                {selectedNode && (
                  <button
                    type="button"
                    title="Focus selected node"
                    aria-label="Focus selected node"
                    onClick={focusSelectedNode}
                  >
                    <Crosshair size={14} />
                  </button>
                )}
              </>
            )}
          </div>
        </div>

        <div className="pv-graph-filters" role="group" aria-label="Filter requirement relationships">
          {(
            [
              ['changes', 'Changes only'],
              ['contradictions', 'Contradictions'],
              ['all', 'All relationships'],
            ] as const
          ).map(([value, text]) => (
            <button
              type="button"
              key={value}
              className={filter === value ? 'active' : ''}
              aria-pressed={filter === value}
              onClick={() => {
                setFilter(value)
                setVisibleCount(24)
                setSelectedNode(null)
                setSelectedEdge(null)
                setSelectedStableId(null)
              }}
            >
              {text}
            </button>
          ))}
        </div>

        {!graph ? (
          <div className="pv-graph-unavailable">Requirement graph is unavailable for this comparison.</div>
        ) : graphMode === 'list' ? (
          <ul className="pv-graph-list-mode">
            {visibleNodes.map((node) => (
              <li key={node.id}>
                <button type="button" className={selectedNode === node.id ? 'selected' : ''} onClick={() => selectNode(node)}>
                  <span className={`pv-change-badge ${node.change_type}`}>{labels[node.change_type] ?? node.change_type}</span>
                  <span className="pv-list-label">{node.label}</span>
                  <small>Version {node.version_id === comparison.base_version_id ? baseNumber : targetNumber}</small>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <>
            <div
              className="pv-graph-viewport"
              tabIndex={0}
              aria-label={`Requirement graph from version ${baseNumber} to version ${targetNumber}`}
            >
              <div
                className="pv-graph-canvas"
                style={{
                  transform: `scale(${scale})`,
                  minHeight: `${Math.max(210, maxRows * 106 + 72)}px`,
                }}
              >
                <div className="pv-graph-columns">
                  <div>
                    <strong>Version {baseNumber}</strong>
                    <span>Base requirements</span>
                  </div>
                  <div aria-hidden="true">Relationship</div>
                  <div>
                    <strong>Version {targetNumber}</strong>
                    <span>Target requirements</span>
                  </div>
                </div>
                <svg
                  className="pv-connectors"
                  viewBox={`0 0 1000 ${Math.max(210, maxRows * 106 + 72)}`}
                  preserveAspectRatio="none"
                  aria-label="Requirement relationship connectors"
                  role="img"
                >
                  {edges.map((edge, idx) => {
                    const leftIndex = leftNodes.findIndex((node) => node.id === edge.source)
                    const rightIndex = rightNodes.findIndex((node) => node.id === edge.target)
                    const reverseLeft = leftNodes.findIndex((node) => node.id === edge.target)
                    const reverseRight = rightNodes.findIndex((node) => node.id === edge.source)
                    const from = leftIndex >= 0 ? leftIndex : reverseLeft
                    const to = rightIndex >= 0 ? rightIndex : reverseRight
                    if (from < 0 || to < 0) return null
                    const y1 = 66 + from * 106 + 40
                    const y2 = 66 + to * 106 + 40
                    const isSelected = selectedEdge === edge.id
                    const isHighlighted =
                      hoveredNodeId !== null && (edge.source === hoveredNodeId || edge.target === hoveredNodeId)
                    const isDimmed =
                      hoveredNodeId !== null && !isHighlighted
                    return (
                      <g
                        key={edge.id}
                        className={`${edgeClass(edge.relationship)} ${isSelected || isHighlighted ? 'selected' : ''} ${isDimmed ? 'dimmed' : ''}`}
                      >
                        <path
                          className="pv-connector-line"
                          pathLength={1}
                          style={{ animationDelay: `${Math.min(idx, 12) * 35}ms` }}
                          d={`M 355 ${y1} C 470 ${y1}, 530 ${y2}, 645 ${y2}`}
                        />
                        <path
                          className="pv-connector-hit"
                          d={`M 355 ${y1} C 470 ${y1}, 530 ${y2}, 645 ${y2}`}
                          onClick={() => selectEdge(edge)}
                          role="button"
                          tabIndex={0}
                          aria-label={`${labels[edge.relationship] ?? edge.relationship}: ${edge.explanation}`}
                          onKeyDown={(event) => {
                            if (event.key === 'Enter' || event.key === ' ') {
                              event.preventDefault()
                              selectEdge(edge)
                            }
                          }}
                        />
                        <title>
                          {labels[edge.relationship] ?? edge.relationship}: {edge.explanation}
                        </title>
                      </g>
                    )
                  })}
                </svg>
                <div className="pv-graph-rows">
                  {Array.from({ length: maxRows }, (_, index) => (
                    <div className="pv-graph-row" key={index}>
                      <NodeCard
                        node={leftNodes[index]}
                        delay={Math.min(index, 10) * 35}
                        selected={selectedNode === leftNodes[index]?.id}
                        emphasized={!!activeNodeIds?.has(leftNodes[index]?.id ?? '')}
                        dimmed={!!activeNodeIds && !activeNodeIds.has(leftNodes[index]?.id ?? '')}
                        onHover={setHoveredNodeId}
                        onClick={selectNode}
                      />
                      <span className="pv-edge-label" aria-hidden="true">
                        {(() => {
                          const edge = edges.find(
                            (item) =>
                              (item.source === leftNodes[index]?.id && item.target === rightNodes[index]?.id) ||
                              (item.target === leftNodes[index]?.id && item.source === rightNodes[index]?.id),
                          )
                          return edge ? labels[edge.relationship] ?? edge.relationship : ''
                        })()}
                      </span>
                      <NodeCard
                        node={rightNodes[index]}
                        delay={Math.min(index, 10) * 35 + 30}
                        selected={selectedNode === rightNodes[index]?.id}
                        emphasized={!!activeNodeIds?.has(rightNodes[index]?.id ?? '')}
                        dimmed={!!activeNodeIds && !activeNodeIds.has(rightNodes[index]?.id ?? '')}
                        onHover={setHoveredNodeId}
                        onClick={selectNode}
                      />
                    </div>
                  ))}
                </div>
              </div>
            </div>
            <div className="pv-graph-legend" aria-label="Relationship legend">
              <span><i className="added" />Added</span>
              <span><i className="modified" />Modified</span>
              <span><i className="clarified" />Clarified</span>
              <span><i className="contradicts" />Contradiction</span>
              <span><i className="uncertain" />Uncertain</span>
              <span><i className="common" />Unchanged</span>
            </div>
            {allRelevantNodes.length > visibleCount && (
              <button
                type="button"
                className="pv-load-graph"
                onClick={() => setVisibleCount((count) => count + 24)}
              >
                Load more relationships ({allRelevantNodes.length - visibleCount} remaining)
              </button>
            )}
            {allRelevantNodes.length === 0 && (
              <div className="pv-graph-empty">No relationships match this filter.</div>
            )}
          </>
        )}

        {(selected || selectedRelation) && (
          <RequirementDrawer
            node={
              selected ??
              (selectedRelation
                ? nodeById.get(selectedRelation.target) ?? nodeById.get(selectedRelation.source)
                : null)
            }
            edge={selectedRelation}
            comparison={comparison}
            baseNumber={baseNumber}
            targetNumber={targetNumber}
            onClose={() => {
              setSelectedNode(null)
              setSelectedEdge(null)
            }}
          />
        )}
      </section>

      <section className="pv-details-section" aria-labelledby="pv-details-title">
        <details open>
          <summary id="pv-details-title">
            <span>
              <strong>Change details</strong>
              <small>Review before-and-after wording and evidence for each classified change.</small>
            </span>
            <ChevronDown size={17} />
          </summary>
          <div className="pv-detail-filters">
            <label>
              Filter by change type
              <select
                aria-label="Filter changes by type"
                value={detailFilter}
                onChange={(event) => setDetailFilter(event.target.value)}
              >
                <option value="all">All classifications</option>
                {Array.from(new Set(comparison.changes.map((item) => item.change_type))).map((type) => (
                  <option key={type} value={type}>
                    {labels[type]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {changes.length ? (
            <div className="pv-change-list">
              {changes.map((change, index) => (
                <ChangeCard
                  key={`${change.base?.stable_id ?? 'new'}-${change.target?.stable_id ?? index}`}
                  change={change}
                  baseNumber={baseNumber}
                  targetNumber={targetNumber}
                  selected={
                    selectedStableId !== null &&
                    (change.base?.stable_id === selectedStableId ||
                      change.target?.stable_id === selectedStableId)
                  }
                  onSelect={() => {
                    const stableId = change.target?.stable_id ?? change.base?.stable_id ?? null
                    setSelectedStableId(stableId)
                    const node =
                      graph?.nodes.find(
                        (item) =>
                          item.stable_requirement_id === stableId &&
                          item.version_id === comparison.target_version_id,
                      ) ?? graph?.nodes.find((item) => item.stable_requirement_id === stableId)
                    if (node) selectNode(node)
                  }}
                />
              ))}
            </div>
          ) : (
            <p className="pv-graph-empty">No changes in this classification.</p>
          )}
        </details>
      </section>
    </div>
  )
}

function edgeClass(relationship: string) {
  return `pv-edge-${relationship.replaceAll('_', '-')}`
}

function NodeCard({
  node,
  delay,
  selected,
  emphasized,
  dimmed,
  onHover,
  onClick,
}: {
  node?: VersionGraphNode
  delay: number
  selected: boolean
  emphasized: boolean
  dimmed: boolean
  onHover: (id: string | null) => void
  onClick: (node: VersionGraphNode) => void
}) {
  if (!node) return <div className="pv-node-placeholder" aria-hidden="true" />
  return (
    <button
      type="button"
      data-node-id={node.id}
      style={{ animationDelay: `${delay}ms` }}
      title={`${labels[node.change_type] ?? node.change_type}: ${node.label}`}
      className={`pv-node ${edgeClass(node.change_type)} ${selected ? 'selected' : emphasized ? 'emphasized' : ''} ${dimmed ? 'dimmed' : ''}`}
      aria-label={`${labels[node.change_type] ?? node.change_type}, ${node.status}, ${node.label}`}
      onMouseEnter={() => onHover(node.id)}
      onMouseLeave={() => onHover(null)}
      onFocus={() => onHover(node.id)}
      onBlur={() => onHover(null)}
      onClick={() => onClick(node)}
    >
      <span className="pv-node-type">
        {labels[node.change_type] ?? node.change_type} · {node.status}
      </span>
      <span>{node.label}</span>
    </button>
  )
}

function ChangeCard({
  change,
  baseNumber,
  targetNumber,
  selected,
  onSelect,
}: {
  change: VersionRequirementChange
  baseNumber: number
  targetNumber: number
  selected: boolean
  onSelect: () => void
}) {
  const [evidenceOpen, setEvidenceOpen] = useState(false)
  const oldText = change.base?.statement ?? ''
  const newText = change.target?.statement ?? ''
  return (
    <article className={`pv-change-card type-${change.change_type} ${selected ? 'selected' : ''}`} onClick={onSelect}>
      <div className="pv-change-card-head">
        <span className={`pv-change-badge ${change.change_type}`}>{labels[change.change_type]}</span>
        <span>{change.match_method.replaceAll('_', ' ')}</span>
      </div>
      <div className="pv-wordings">
        <section>
          <small>BEFORE (Version {baseNumber})</small>
          <p>{oldText ? <WordDiff oldText={oldText} newText={newText} side="old" /> : <em>Not present in base version</em>}</p>
        </section>
        <section>
          <small>AFTER (Version {targetNumber})</small>
          <p>{newText ? <WordDiff oldText={oldText} newText={newText} side="new" /> : <em>Not present in target version</em>}</p>
        </section>
      </div>
      <p className="pv-change-explanation">{change.explanation}</p>
      {change.base?.evidence?.length || change.target?.evidence?.length ? (
        <button
          type="button"
          className="pv-evidence-action"
          aria-expanded={evidenceOpen}
          onClick={(event) => {
            event.stopPropagation()
            setEvidenceOpen((value) => !value)
          }}
        >
          {evidenceOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
          {evidenceOpen ? 'Hide evidence' : 'Show evidence quotations'}
        </button>
      ) : (
        <span className="pv-evidence-unavailable">No evidence quotations returned</span>
      )}
      {evidenceOpen && (
        <div className="pv-change-evidence">
          {[...(change.base?.evidence ?? []), ...(change.target?.evidence ?? [])].map(
            (item, index) =>
              item.quote && <blockquote key={`${item.source_id ?? 'quote'}-${index}`}>“{item.quote}”</blockquote>,
          )}
        </div>
      )}
    </article>
  )
}

function WordDiff({ oldText, newText, side }: { oldText: string; newText: string; side: 'old' | 'new' }) {
  if (oldText === newText || !oldText || !newText) return <>{side === 'old' ? oldText : newText}</>
  const oldWords = oldText.split(/(\s+)/)
  const newWords = newText.split(/(\s+)/)
  const oldSet = new Set(oldWords.filter((word) => !/^\s+$/.test(word)))
  const newSet = new Set(newWords.filter((word) => !/^\s+$/.test(word)))
  return (
    <>
      {(side === 'old' ? oldWords : newWords).map((word, index) => {
        if (/^\s+$/.test(word)) return word
        const changed = side === 'old' ? !newSet.has(word) : !oldSet.has(word)
        return changed ? (
          side === 'old' ? (
            <del key={`${word}-${index}`}>{word}</del>
          ) : (
            <ins key={`${word}-${index}`}>{word}</ins>
          )
        ) : (
          <span key={`${word}-${index}`}>{word}</span>
        )
      })}
    </>
  )
}
