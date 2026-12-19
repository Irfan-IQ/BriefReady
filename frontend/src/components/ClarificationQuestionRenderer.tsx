import type { ClarificationAnswerValue } from '../types/clarificationForm'
import { isChoiceAnswer, type RenderableQuestion } from '../lib/clarificationValidation'

interface Props {
  question: RenderableQuestion
  index: number
  value: ClarificationAnswerValue | undefined
  onChange: (value: ClarificationAnswerValue) => void
  error?: string
  disabled?: boolean
}

export function ClarificationQuestionRenderer({
  question,
  index,
  value,
  onChange,
  error,
  disabled = false,
}: Props) {
  const cfg = question.validation_config || {}
  const errorId = `cf-err-${question.id}`
  const inputId = `cf-input-${question.id}`

  const choiceVal = isChoiceAnswer(value) ? value : { selected: [] }
  const selectedSet = new Set(choiceVal.selected)

  function handleSingleChoice(optionId: string) {
    if (disabled) return
    if (optionId === '__other__') {
      onChange({ selected: ['__other__'], other_text: choiceVal.other_text ?? '' })
    } else {
      onChange({ selected: [optionId] })
    }
  }

  function handleMultipleChoice(optionId: string) {
    if (disabled) return
    if (optionId === '__unsure__') {
      if (selectedSet.has('__unsure__')) {
        onChange(null)
      } else {
        onChange({ selected: ['__unsure__'] })
      }
      return
    }
    const next = new Set(choiceVal.selected.filter((id) => id !== '__unsure__'))
    if (next.has(optionId)) {
      next.delete(optionId)
    } else {
      next.add(optionId)
    }
    if (next.size === 0) {
      onChange(null)
      return
    }
    const nextSelected = Array.from(next)
    onChange({
      selected: nextSelected,
      ...(next.has('__other__') ? { other_text: choiceVal.other_text ?? '' } : {}),
    })
  }

  return (
    <div
      className={`cf-question-card${error ? ' has-error' : ''}`}
      data-question-id={question.id}
    >
      <div className="cf-question-head">
        <span className="cf-question-num">Q{index + 1}</span>
        <div className="cf-question-titles">
          <label className="cf-question-label" htmlFor={inputId}>
            {question.question_text}
            {question.required && <span className="cf-required" aria-label="Required"> *</span>}
          </label>
          {question.description && (
            <p className="cf-question-desc">{question.description}</p>
          )}
        </div>
      </div>

      {question.question_type === 'single_choice' && (
        <div className="cf-choice-list" role="radiogroup" aria-labelledby={inputId} aria-describedby={error ? errorId : undefined}>
          {question.options.map((opt) => {
            const checked = selectedSet.has(opt.id)
            return (
              <label key={opt.id} className={`cf-choice-card${checked ? ' selected' : ''}`}>
                <input
                  type="radio"
                  name={`cf-q-${question.id}`}
                  checked={checked}
                  disabled={disabled}
                  onChange={() => handleSingleChoice(opt.id)}
                />
                <span>{opt.label}</span>
              </label>
            )
          })}
          {cfg.allow_other && (
            <div className="cf-other-wrap">
              <label className={`cf-choice-card${selectedSet.has('__other__') ? ' selected' : ''}`}>
                <input
                  type="radio"
                  name={`cf-q-${question.id}`}
                  checked={selectedSet.has('__other__')}
                  disabled={disabled}
                  onChange={() => handleSingleChoice('__other__')}
                />
                <span>Other</span>
              </label>
              {selectedSet.has('__other__') && (
                <input
                  type="text"
                  className="cf-input cf-other-input"
                  placeholder="Please specify..."
                  aria-label="Other response"
                  value={choiceVal.other_text ?? ''}
                  disabled={disabled}
                  maxLength={1000}
                  onChange={(e) => onChange({ selected: ['__other__'], other_text: e.target.value })}
                />
              )}
            </div>
          )}
          {cfg.allow_unsure && (
            <label className={`cf-choice-card cf-unsure-card${selectedSet.has('__unsure__') ? ' selected' : ''}`}>
              <input
                type="radio"
                name={`cf-q-${question.id}`}
                checked={selectedSet.has('__unsure__')}
                disabled={disabled}
                onChange={() => handleSingleChoice('__unsure__')}
              />
              <span>Not decided yet</span>
            </label>
          )}
        </div>
      )}

      {question.question_type === 'multiple_choice' && (
        <div className="cf-choice-group">
          <p className="cf-choice-hint">
            Select all that apply
            {cfg.min_selections != null && cfg.max_selections != null
              ? ` (${cfg.min_selections}–${cfg.max_selections})`
              : cfg.min_selections != null
                ? ` (at least ${cfg.min_selections})`
                : cfg.max_selections != null
                  ? ` (up to ${cfg.max_selections})`
                  : ''}
            .
          </p>
          <div className="cf-choice-list" role="group" aria-labelledby={inputId} aria-describedby={error ? errorId : undefined}>
            {question.options.map((opt) => {
              const checked = selectedSet.has(opt.id)
              return (
                <label key={opt.id} className={`cf-choice-card${checked ? ' selected' : ''}`}>
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => handleMultipleChoice(opt.id)}
                  />
                  <span>{opt.label}</span>
                </label>
              )
            })}
            {cfg.allow_other && (
              <div className="cf-other-wrap">
                <label className={`cf-choice-card${selectedSet.has('__other__') ? ' selected' : ''}`}>
                  <input
                    type="checkbox"
                    checked={selectedSet.has('__other__')}
                    disabled={disabled}
                    onChange={() => handleMultipleChoice('__other__')}
                  />
                  <span>Other</span>
                </label>
                {selectedSet.has('__other__') && (
                  <input
                    type="text"
                    className="cf-input cf-other-input"
                    placeholder="Please specify..."
                    aria-label="Other response"
                    value={choiceVal.other_text ?? ''}
                    disabled={disabled}
                    maxLength={1000}
                    onChange={(e) =>
                      onChange({
                        selected: choiceVal.selected,
                        other_text: e.target.value,
                      })
                    }
                  />
                )}
              </div>
            )}
            {cfg.allow_unsure && (
              <label className={`cf-choice-card cf-unsure-card${selectedSet.has('__unsure__') ? ' selected' : ''}`}>
                <input
                  type="checkbox"
                  checked={selectedSet.has('__unsure__')}
                  disabled={disabled}
                  onChange={() => handleMultipleChoice('__unsure__')}
                />
                <span>Not decided yet</span>
              </label>
            )}
          </div>
        </div>
      )}

      {question.question_type === 'short_text' && (
        <input
          id={inputId}
          type="text"
          className="cf-input"
          value={typeof value === 'string' ? value : ''}
          disabled={disabled}
          maxLength={cfg.max_length ?? 500}
          placeholder="Your answer..."
          aria-invalid={Boolean(error)}
          aria-describedby={error ? errorId : undefined}
          onChange={(e) => onChange(e.target.value || null)}
        />
      )}

      {question.question_type === 'long_text' && (
        <div className="cf-textarea-wrap">
          <textarea
            id={inputId}
            className="cf-textarea"
            rows={4}
            value={typeof value === 'string' ? value : ''}
            disabled={disabled}
            maxLength={cfg.max_length ?? 10000}
            placeholder="Write your response..."
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
            onChange={(e) => onChange(e.target.value || null)}
          />
          <div className="cf-char-count">
            {typeof value === 'string' ? value.length : 0}
            {cfg.max_length ? ` / ${cfg.max_length}` : ''} characters
          </div>
        </div>
      )}

      {question.question_type === 'number' && (
        <div className="cf-number-wrap">
          <input
            id={inputId}
            type="number"
            step="any"
            className="cf-input"
            value={typeof value === 'number' ? String(value) : ''}
            disabled={disabled}
            min={cfg.minimum ?? undefined}
            max={cfg.maximum ?? undefined}
            placeholder="0"
            aria-invalid={Boolean(error)}
            aria-describedby={error ? errorId : undefined}
            onChange={(e) => {
              const raw = e.target.value
              if (raw === '') {
                onChange(null)
                return
              }
              const parsed = Number(raw)
              if (Number.isFinite(parsed)) {
                onChange(parsed)
              }
            }}
          />
          {cfg.unit && <span className="cf-number-unit">{cfg.unit}</span>}
        </div>
      )}

      {question.question_type === 'date' && (
        <input
          id={inputId}
          type="date"
          className="cf-input cf-date-input"
          value={typeof value === 'string' ? value : ''}
          disabled={disabled}
          min={cfg.min_date ?? undefined}
          max={cfg.max_date ?? undefined}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? errorId : undefined}
          onChange={(e) => onChange(e.target.value || null)}
        />
      )}

      {question.question_type === 'boolean' && (
        <div className="cf-boolean-row" role="radiogroup" aria-labelledby={inputId} aria-describedby={error ? errorId : undefined}>
          <label className={`cf-choice-card cf-boolean-card${value === true ? ' selected' : ''}`}>
            <input
              type="radio"
              name={`cf-bool-${question.id}`}
              checked={value === true}
              disabled={disabled}
              onChange={() => onChange(true)}
            />
            <span>Yes</span>
          </label>
          <label className={`cf-choice-card cf-boolean-card${value === false ? ' selected' : ''}`}>
            <input
              type="radio"
              name={`cf-bool-${question.id}`}
              checked={value === false}
              disabled={disabled}
              onChange={() => onChange(false)}
            />
            <span>No</span>
          </label>
        </div>
      )}

      {error && (
        <p id={errorId} className="cf-field-error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
