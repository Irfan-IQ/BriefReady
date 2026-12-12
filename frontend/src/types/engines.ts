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
  clarification_question_ids: string[]
}

export interface BlockedTask {
  task: ActionTask
  blocking_requirement_ids: string[]
  blocking_clarification_ids: string[]
  blocking_task_ids: string[]
  reason: string
}

export interface GraphNode { id: string; title: string; level: number; category: string; blocked: boolean }
export interface GraphEdge { source: string; target: string }

export interface ActionBriefResult {
  tasks: ActionTask[]
  ordered_tasks: ActionTask[]
  nodes: GraphNode[]
  edges: GraphEdge[]
  dependency_levels: string[][]
  parallel_groups: string[][]
  blocked_tasks: BlockedTask[]
  cycle_task_ids: string[]
  validation_errors: string[]
}

export interface TechnologyWeights {
  dev_speed: number
  deployment_simplicity: number
  scalability: number
  cost_efficiency: number
  maintainability: number
  team_familiarity: number
}

export interface TechnologyRecommendationInput {
  project_type: 'software' | 'other' | 'unknown'
  requirements: ExtractedRequirement[]
  rule_candidates: TechnologyStackCandidate[]
  gemini_candidates: TechnologyStackCandidate[]
  team_familiarity: Record<string, number>
  weights: TechnologyWeights
}

export interface TechnologyRecommendationResult { ranked_candidates: TechnologyStackCandidate[]; warnings: string[] }
