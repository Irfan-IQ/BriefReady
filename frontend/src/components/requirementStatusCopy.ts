import type { RequirementStatus } from '../types/api'

export type StatusKey = RequirementStatus | 'all'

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
