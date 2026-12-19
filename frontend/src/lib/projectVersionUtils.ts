import type { ProjectVersionMetadata, VersionComparisonGraph, VersionConflict, VersionGraphEdge } from '../types/projectVersions'

export type VersionGraphFilter = 'changes' | 'contradictions' | 'all'

export function selectVersionPair(items: ProjectVersionMetadata[], requestedBase?: string | null, requestedTarget?: string | null) {
  const ids = new Set(items.map((item) => item.id))
  const base = requestedBase && ids.has(requestedBase) && requestedBase !== requestedTarget
    ? requestedBase
    : items.length > 1 ? items[1].id : items[0]?.id ?? ''
  const target = requestedTarget && ids.has(requestedTarget) && requestedTarget !== base
    ? requestedTarget
    : items[0]?.id ?? ''
  return { base, target }
}

export function swapVersionPair(base: string, target: string) { return { base: target, target: base } }

export function filterVersionGraph(graph: VersionComparisonGraph, conflicts: VersionConflict[], filter: VersionGraphFilter): { nodes: VersionComparisonGraph['nodes']; edges: VersionGraphEdge[] } {
  const edges = graph.edges.filter((edge) => {
    if (filter === 'all') return true
    if (filter === 'contradictions') return edge.relationship === 'contradicts' || edge.relationship === 'potential_conflict'
    return edge.relationship !== 'common'
  })
  if (filter === 'all') return { nodes: graph.nodes, edges }
  const nodeIds = new Set(edges.flatMap((edge) => [edge.source, edge.target]))
  if (filter === 'changes') graph.nodes.filter((node) => node.change_type !== 'common').forEach((node) => nodeIds.add(node.id))
  if (filter === 'contradictions') conflicts.filter((conflict) => conflict.classification === 'unresolved' || conflict.classification === 'uncertain').forEach((conflict) => {
    graph.nodes.filter((node) => node.stable_requirement_id === conflict.related_requirement_id || node.stable_requirement_id === conflict.target_requirement_id).forEach((node) => nodeIds.add(node.id))
  })
  return { nodes: graph.nodes.filter((node) => nodeIds.has(node.id)), edges }
}

export function supportsProjectSnapshot(snapshotFormat: string, schemaVersion: number) {
  return snapshotFormat === 'project_requirement_ledger' && schemaVersion === 1
}
