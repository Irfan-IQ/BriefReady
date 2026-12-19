export type VersionChangeType = 'common' | 'added' | 'removed' | 'modified' | 'clarified' | 'superseded' | 'rejected' | 'uncertain'
export type VersionMatchMethod = 'stable_id' | 'explicit_supersession' | 'exact_content' | 'semantic_equivalence' | 'semantic_clarification' | 'unresolved'

export interface ProjectVersionMetadata {
  id: string; project_id: string; created_by_user_id: string; version_number: number; title: string; description: string
  snapshot_format: string; schema_version: number; content_digest: string; created_at: string
}
export interface ProjectVersionDetail extends ProjectVersionMetadata {
  snapshot: Record<string, unknown>; source_metadata: Record<string, unknown> | null
}
export interface ProjectVersionHistory { items: ProjectVersionMetadata[]; next_before_version: number | null }
export interface VersionEvidence { source_id?: string; quote?: string; start?: number; end?: number; [key: string]: unknown }
export interface SnapshotRequirement {
  stable_id: string; statement: string; category: string; status: string; lifecycle: string; modality?: string; polarity?: string
  verification?: { state: string; method?: string; issues?: string[] }; evidence?: VersionEvidence[]; source_references?: string[]
  conflicts_with?: string[]; superseded_by?: string | null; review_reason?: string; last_event?: Record<string, unknown>
}
export interface VersionRequirementChange {
  change_type: VersionChangeType; match_method: VersionMatchMethod; base: SnapshotRequirement | null; target: SnapshotRequirement | null
  flags: string[]; explanation: string; similarity_score: number | null
}
export interface VersionConflict {
  id: string; base_requirement_id: string | null; target_requirement_id: string; related_requirement_id: string
  source: 'ledger' | 'semantic' | 'revision'; classification: 'unresolved' | 'intentional_revision' | 'resolved' | 'uncertain'
  explanation: string; review_recommended: boolean; evidence: VersionEvidence[]
}
export interface VersionComparisonSummary {
  common: number; added: number; removed: number; modified: number; clarified: number; superseded: number; rejected: number; uncertain: number; unresolved_conflicts: number
}
export interface VersionGraphNode { id: string; version_id: string; stable_requirement_id: string; label: string; status: string; lifecycle: string; change_type: VersionChangeType }
export interface VersionGraphEdge { id: string; source: string; target: string; relationship: 'common' | 'modified' | 'clarified' | 'supersedes' | 'contradicts' | 'potential_conflict' | 'uncertain_match'; explanation: string }
export interface VersionComparisonGraph { nodes: VersionGraphNode[]; edges: VersionGraphEdge[]; summary: VersionComparisonSummary }
export interface VersionComparison {
  project_id: string; base_version_id: string; target_version_id: string; snapshot_format: string; schema_version: number
  comparison_status: 'complete' | 'limited'; semantic_status: 'available' | 'off' | 'unavailable' | 'bounded' | 'timed_out'
  changes: VersionRequirementChange[]; conflicts: VersionConflict[]; summary: VersionComparisonSummary; warnings: string[]; graph: VersionComparisonGraph | null
}
export interface CompareVersionsRequest { base_version_id: string; target_version_id: string; include_graph?: boolean; graph_change_types?: VersionChangeType[] }
