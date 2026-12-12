import type { ClarificationWeights } from '../types/engines'

export const clarificationPresets = {
  balanced: { business_impact: .25, dependency_blocking: .25, urgency: .20, scope_ambiguity: .15, rework_risk: .15 },
  impact: { business_impact: .45, dependency_blocking: .25, urgency: .10, scope_ambiguity: .10, rework_risk: .10 },
  urgency: { business_impact: .15, dependency_blocking: .15, urgency: .45, scope_ambiguity: .10, rework_risk: .15 },
} satisfies Record<string, ClarificationWeights>

export type ClarificationPreset = keyof typeof clarificationPresets
