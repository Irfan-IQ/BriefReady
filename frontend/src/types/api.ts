/** Mirrors backend/app/schemas.py. JSON fixtures live in shared/fixtures/. */
export type RequirementStatus = 'confirmed' | 'unclear' | 'missing'
export type RequirementCategory = 'deliverable' | 'feature' | 'constraint' | 'deadline' | 'responsibility' | 'other'

export interface ClientInput {
  text: string
  source_id: string
  project_type: 'software' | 'other' | 'unknown'
}

export interface SourceEvidence {
  source_id: string
  quote: string
  start: number
  end: number
}

export interface ExtractedRequirement {
  id: string
  category: RequirementCategory
  statement: string
  status: RequirementStatus
  confidence: number // 0 through 1
  evidence: SourceEvidence[]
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
}

export interface ActionTask {
  id: string
  title: string
  description: string
  priority: number // 1 (highest) through 3
  depends_on: string[]
  requirement_ids: string[]
}

export interface TechnologyStackCandidate {
  id: string
  name: string
  rationale: string
  score: number | null // 0 through 100; null means unranked
  criterion_scores: Record<string, number>
  requirement_ids: string[]
}

export interface AnalysisResponse {
  analysis_id: string
  input: ClientInput
  requirements: ExtractedRequirement[]
  extractor_results: ExtractorResult[]
  questions: ClarificationQuestion[]
  tasks: ActionTask[]
  stack_candidates: TechnologyStackCandidate[]
  brief_markdown: string
}
