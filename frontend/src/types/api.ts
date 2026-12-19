/** Mirrors backend/app/schemas.py. JSON fixtures live in shared/fixtures/. */
export type RequirementStatus = 'confirmed' | 'unclear' | 'missing'
export type RequirementCategory = 'deliverable' | 'feature' | 'constraint' | 'deadline' | 'responsibility' | 'other'

export interface ClientInput {
  text: string
  source_id: string
  project_type: 'software' | 'hardware' | 'other' | 'unknown'
}

export interface StatelessAnalysisRequest {
  input: ClientInput
  project_context: string
}

export interface SourceEvidence {
  source_id: string
  quote: string
  start: number
  end: number
}

export interface ExtractedRequirement {
  id: string
  stable_id?: string | null
  change_type?: 'new' | 'unchanged' | 'clarified' | 'possible_change' | null
  category: RequirementCategory
  statement: string
  status: RequirementStatus
  confidence: number // 0 through 1
  evidence: SourceEvidence[]
  modality?: 'required' | 'preferred' | 'optional' | 'conditional' | 'prohibited' | 'undecided' | null
  polarity?: 'positive' | 'negative' | null
  evidence_ids?: string[]
  verification?: { state: 'pending' | 'supported' | 'contradicted' | 'unsupported' | 'uncertain' | 'not_applicable'; method: string | null; issues: string[] } | null
}

export interface ExtractorResult {
  extractor: 'gemini' | 'spacy' | 'regex'
  requirements: ExtractedRequirement[]
  warnings: string[]
}

export interface ClarificationQuestion {
  id: string
  question: string
  priority: number // 1 (highest) through 3
  requirement_ids: string[]
  reason: string
  ambiguity: 'missing' | 'unclear' | 'conflict'
  blocking: boolean
  suggested_format: string | null
}

export type ActionTaskCategory = 'discovery' | 'design' | 'build' | 'integration' | 'testing' | 'launch' | 'other'

export interface ActionTask {
  id: string
  blocked?: boolean
  blocked_reason?: string
  conditional?: boolean
  preference?: boolean
  title: string
  description: string
  priority: number // 1 (highest) through 3
  depends_on: string[]
  requirement_ids: string[]
  category: ActionTaskCategory
  blocking_clarification_ids: string[]
  explanation: string
}

export type TechnologyRole = 'frontend' | 'backend' | 'database' | 'auth' | 'deployment' | 'realtime' | 'storage' | 'ai' | 'mobile' | 'orchestration' | 'transformation' | 'warehouse' | 'internal_tool'

export interface TechnologyComponent {
  role: TechnologyRole
  name: string
  description: string
}

export interface TechnologyStackCandidate {
  id: string
  name: string
  rationale: string
  score: number | null // 0 through 100; null means unranked
  criterion_scores: Record<string, number>
  requirement_ids: string[]
  components: TechnologyComponent[]
  advantages: string[]
  tradeoffs: string[]
  alternatives: string[]
  compatibility_warnings: string[]
  source: 'rule' | 'gemini'
}

export interface VerificationReport {
  status: 'not_run' | 'passed' | 'needs_review' | 'limited'
  issues: {
    checker: 'spacy' | 'regex'
    kind: 'unsupported_value' | 'contradiction' | 'unsupported_entity' | 'unverified_capability'
    message: string
    generated_quote: string
    source_quote: string | null
    requirement_id: string | null
  }[]
  limitations: string[]
  initial_issue_count?: number | null
  revision_attempts?: number
  revision_history?: {
    attempt: number
    issues_before: number
    issues_after: number | null
    accepted: boolean
    outcome: string
  }[]
  revision_stop_reason?: string | null
  requirement_results?: {
    requirement_id: string
    state: 'pending' | 'supported' | 'contradicted' | 'unsupported' | 'uncertain' | 'not_applicable'
    cited_evidence_ids: string[]
    retrieved_evidence_ids: string[]
    deterministic_findings: string[]
    semantic_relationship: 'entailment' | 'contradiction' | 'neutral' | 'conflict' | 'unavailable' | null
    nli_scores: Record<string, number>
    method: string
    severity: 'none' | 'info' | 'warning' | 'error'
    explanation: string
  }[]
  coverage_findings?: {
    source_id: string
    segment_id: string
    source_quote: string
    state: 'covered' | 'potential_omission' | 'uncertain'
    matched_requirement_ids: string[]
    explanation: string
  }[]
  semantic_available?: boolean | null
  processing_ms?: number | null
  stage_timings_ms?: Record<string, number>
}

export interface AnalysisResponse {
  analysis_id: string
  chat_title: string
  analysis_status: 'complete' | 'degraded' | 'mock'
  warnings: string[]
  input: ClientInput
  requirements: ExtractedRequirement[]
  extractor_results: ExtractorResult[]
  questions: ClarificationQuestion[]
  tasks: ActionTask[]
  stack_candidates: TechnologyStackCandidate[]
  brief_markdown: string
  action_draft_markdown?: string
  verification?: VerificationReport
}

export interface Project {
  id: string
  name: string
  description: string
  shared_context?: string
  client_name?: string | null
  project_type?: 'software' | 'hardware' | 'unknown' | 'other'
  deadline?: string | null
  context_files?: ProjectContextFile[]
  metadata_state?: Partial<Record<'client_name' | 'project_type' | 'deadline', ProjectMetadataState>>
  created_at: string
  updated_at: string
}

export interface ProjectMetadataState {
  source?: 'manual' | 'inferred'
  quote?: string
  run_id?: string
  locked?: boolean
  suggestion?: { value: string; quote: string; run_id: string }
}

export interface ProjectContextFile { name: string; size: number }
export interface ProjectCreate {
  name: string
  client_name?: string | null
  project_type?: 'software' | 'hardware' | 'unknown' | 'other'
  deadline?: string | null
  shared_context?: string
  context_files?: ProjectContextFile[]
}
export interface ProjectUpdate {
  name?: string
  client_name?: string | null
  project_type?: Project['project_type']
  deadline?: string | null
  shared_context?: string
  context_files?: ProjectContextFile[]
  rejected_metadata?: ('client_name' | 'project_type' | 'deadline')[]
}

export interface ProjectContext { project_id: string; shared_context: string }
export interface ProjectKnowledge extends ProjectContext {
  confirmed_requirements: ExtractedRequirement[]
  unresolved_requirements: ExtractedRequirement[]
  open_questions: ClarificationQuestion[]
  latest_brief_markdown: string
}

export interface ProjectRequirementLedger {
  project_id: string
  records: { stable_id: string; requirement: ExtractedRequirement; lifecycle: 'active' | 'review' | 'superseded' | 'rejected'; review_reason: string; superseded_by?: string | null; conflicts_with?: string[]; history: { analysis_id?: string; requirement_id?: string; statement?: string; change: string }[] }[]
  requirements: ExtractedRequirement[]
  questions: ClarificationQuestion[]
  tasks: ActionTask[]
  stack_candidates: TechnologyStackCandidate[]
  brief_markdown: string
}

export interface Chat {
  id: string
  project_id: string | null
  title: string
  created_at: string
  updated_at: string
}

export interface AnalysisRun {
  id: string
  chat_id: string
  source_message_id: string
  created_at: string
  response: AnalysisResponse
}

export interface AnalysisRunSummary {
  id: string
  chat_id: string
  source_message_id: string
  created_at: string
  input_preview: string
}

export interface BriefVersion {
  origin?: 'generated' | 'user_authored'
  id: string
  analysis_run_id: string
  version: number
  content: string
  created_at: string
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: { field: string; message: string }[] }
}
