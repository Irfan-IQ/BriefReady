import type {
  ChoiceAnswerValue,
  ClarificationAnswerValue,
  PublicQuestionResponse,
  QuestionResponse,
} from '../types/clarificationForm'

export type RenderableQuestion = PublicQuestionResponse | QuestionResponse

export function isChoiceAnswer(value: ClarificationAnswerValue | undefined): value is ChoiceAnswerValue {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value) && 'selected' in value)
}

export function isAnswered(question: RenderableQuestion, value: ClarificationAnswerValue | undefined): boolean {
  if (value === undefined || value === null) return false
  switch (question.question_type) {
    case 'single_choice':
    case 'multiple_choice':
      return isChoiceAnswer(value) && value.selected.length > 0
    case 'short_text':
    case 'long_text':
    case 'date':
      return typeof value === 'string' && value.trim().length > 0
    case 'number':
      return typeof value === 'number' && Number.isFinite(value)
    case 'boolean':
      return typeof value === 'boolean'
  }
}

export function validateQuestionAnswer(
  question: RenderableQuestion,
  value: ClarificationAnswerValue | undefined,
): string | null {
  const cfg = question.validation_config || {}

  if (!isAnswered(question, value)) {
    if (question.required) {
      return 'This question is required.'
    }
    return null
  }

  switch (question.question_type) {
    case 'single_choice':
    case 'multiple_choice': {
      if (!isChoiceAnswer(value)) return 'Please select a valid option.'
      const selected = value.selected
      if (selected.includes('__unsure__')) {
        if (selected.length !== 1) return '"Not decided yet" must be selected alone.'
        return null
      }
      if (selected.includes('__other__')) {
        if (!value.other_text || !value.other_text.trim()) {
          return 'Please enter your custom answer for "Other".'
        }
        if (value.other_text.length > 1000) {
          return 'Custom answer must be 1000 characters or fewer.'
        }
      }
      if (question.question_type === 'single_choice' && selected.length > 1) {
        return 'Please select only one option.'
      }
      if (cfg.min_selections != null && selected.length < cfg.min_selections) {
        return `Please select at least ${cfg.min_selections} option${cfg.min_selections === 1 ? '' : 's'}.`
      }
      if (cfg.max_selections != null && selected.length > cfg.max_selections) {
        return `Please select at most ${cfg.max_selections} option${cfg.max_selections === 1 ? '' : 's'}.`
      }
      return null
    }

    case 'short_text':
    case 'long_text': {
      if (typeof value !== 'string') return 'Please enter text.'
      const absoluteMax = question.question_type === 'short_text' ? 500 : 10000
      const maxLen = cfg.max_length != null ? Math.min(cfg.max_length, absoluteMax) : absoluteMax
      if (cfg.min_length != null && value.length < cfg.min_length) {
        return `Please enter at least ${cfg.min_length} character${cfg.min_length === 1 ? '' : 's'}.`
      }
      if (value.length > maxLen) {
        return `Please keep your answer within ${maxLen} characters.`
      }
      return null
    }

    case 'number': {
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        return 'Please enter a valid number.'
      }
      if (cfg.minimum != null && value < cfg.minimum) {
        return `Value must be at least ${cfg.minimum}${cfg.unit ? ` ${cfg.unit}` : ''}.`
      }
      if (cfg.maximum != null && value > cfg.maximum) {
        return `Value must be at most ${cfg.maximum}${cfg.unit ? ` ${cfg.unit}` : ''}.`
      }
      return null
    }

    case 'date': {
      if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
        return 'Please enter a valid date (YYYY-MM-DD).'
      }
      if (cfg.min_date && value < cfg.min_date) {
        return `Date must be on or after ${cfg.min_date}.`
      }
      if (cfg.max_date && value > cfg.max_date) {
        return `Date must be on or before ${cfg.max_date}.`
      }
      return null
    }

    case 'boolean': {
      if (typeof value !== 'boolean') {
        return 'Please select Yes or No.'
      }
      return null
    }
  }
}

export function validateAllAnswers(
  questions: RenderableQuestion[],
  answers: Record<string, ClarificationAnswerValue>,
): Record<string, string> {
  const errors: Record<string, string> = {}
  for (const q of questions) {
    const err = validateQuestionAnswer(q, answers[q.id])
    if (err) errors[q.id] = err
  }
  return errors
}
