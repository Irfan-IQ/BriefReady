import type { TechnologyWeights } from '../types/engines'

export const technologyPresets = {
  balanced: { dev_speed: .2, deployment_simplicity: .15, scalability: .2, cost_efficiency: .15, maintainability: .2, team_familiarity: .1 },
  speed: { dev_speed: .4, deployment_simplicity: .2, scalability: .1, cost_efficiency: .1, maintainability: .1, team_familiarity: .1 },
  scale: { dev_speed: .1, deployment_simplicity: .1, scalability: .4, cost_efficiency: .1, maintainability: .2, team_familiarity: .1 },
  budget: { dev_speed: .1, deployment_simplicity: .15, scalability: .1, cost_efficiency: .4, maintainability: .15, team_familiarity: .1 },
} satisfies Record<string, TechnologyWeights>

export type TechnologyPreset = keyof typeof technologyPresets
