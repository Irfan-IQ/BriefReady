import type { ActionTask, ClarificationQuestion, ExtractedRequirement, TechnologyStackCandidate } from './api'

export interface ClarificationWeights {
  business_impact: number
  dependency_blocking: number
  urgency: number
  scope_ambiguity: number
  rework_risk: number
}

export interface ClarificationRankingInput {
  questions: ClarificationQuestion[]
  requirements: ExtractedRequirement[]
  weights: ClarificationWeights
}

export interface RankedClarification {
  question_id: string
  question: string
  rank: number
  score: number
  criterion_scores: Record<string, number>
  weights: Record<string, number>
  priority_category: 'high' | 'medium' | 'low'
  explanation: string
}

export interface ClarificationRankingResult { ranked: RankedClarification[]; warnings: string[] }

export interface ActionBriefInput {
  requirements: ExtractedRequirement[]
  candidate_tasks: ActionTask[]
}

export interface BlockedTask {
  task: ActionTask
  blocking_requirement_ids: string[]
}

export interface ActionBriefResult {
  ordered_tasks: ActionTask[]
  blocked_tasks: BlockedTask[]
  cycle_task_ids: string[]
}

export interface TechnologyWeights {
  fast_deployment: number
  scalability: number
  execution_speed: number
}

export interface TechnologyRecommendationInput {
  project_type: 'software' | 'other' | 'unknown'
  requirements: ExtractedRequirement[]
  rule_candidates: TechnologyStackCandidate[]
  gemini_candidates: TechnologyStackCandidate[]
  weights: TechnologyWeights
}

export interface TechnologyRecommendationResult { ranked_candidates: TechnologyStackCandidate[] }
