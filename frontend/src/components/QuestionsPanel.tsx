import { useEffect, useRef, useState } from 'react'
import { Check, ClipboardList, Copy, Mail, Pencil, Sparkles } from 'lucide-react'
import { useApi } from '../lib/hooks'
import { clarificationPresets, type ClarificationPreset } from '../lib/clarificationPresets'
import type { ClarificationQuestion } from '../types/api'
import type { ClarificationRankingResult, RankedClarification } from '../types/engines'

interface Props {
  projectId: string
  chatId: string
  runId: string
  questions: ClarificationQuestion[]
  focusQuestionId?: string | null
  onCreateForm?: (selectedQuestions: ClarificationQuestion[]) => void
  onGenerateForm?: (selectedQuestions: ClarificationQuestion[]) => void
  generatingForm?: boolean
}

const criterionLabels: Record<string, string> = {
  business_impact: 'Business impact',
  dependency_blocking: 'Dependency',
  urgency: 'Urgency',
  scope_ambiguity: 'Scope ambiguity',
  rework_risk: 'Rework risk',
}

const presetLabels: Record<ClarificationPreset, string> = {
  balanced: 'Balanced',
  impact: 'Business impact',
  urgency: 'Urgency',
}

const ambiguityLabel: Record<ClarificationQuestion['ambiguity'], string> = {
  missing: 'Not specified',
  unclear: 'Unclear detail',
  conflict: 'Conflicting detail',
}

export function QuestionsPanel({ projectId, chatId, runId, questions, focusQuestionId, onCreateForm, onGenerateForm, generatingForm = false }: Props) {
  const api = useApi()
  const [preset, setPreset] = useState<ClarificationPreset>('balanced')
  const [ranking, setRanking] = useState<ClarificationRankingResult | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set(questions.map((item) => item.id)))
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [messageEditable, setMessageEditable] = useState(false)
  const [busy, setBusy] = useState<'rank' | 'message' | 'copy' | ''>(questions.length ? 'rank' : '')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const sequence = useRef(0)
  const validFocusId = focusQuestionId && questions.some((item) => item.id === focusQuestionId)
    ? focusQuestionId
    : null
  const [lastFocusId, setLastFocusId] = useState<string | null>(null)
  const rowRefs = useRef<Record<string, HTMLLIElement | null>>({})

  if (validFocusId !== lastFocusId) {
    setLastFocusId(validFocusId)
    if (validFocusId) setExpandedId(validFocusId)
  }

  useEffect(() => {
    if (!lastFocusId) return
    const node = rowRefs.current[lastFocusId]
    if (node) node.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [lastFocusId, ranking])

  useEffect(() => {
    if (questions.length === 0) return
    const current = ++sequence.current
    api.rerankClarifications(projectId, chatId, runId, clarificationPresets.balanced)
      .then((result) => { if (sequence.current === current) { setRanking(result); setBusy('') } })
      .catch((reason: Error) => { if (sequence.current === current) { setError(`Ranking unavailable: ${reason.message}`); setBusy('') } })
    return () => { sequence.current += 1 }
  }, [api, projectId, chatId, runId, questions])

  async function changePreset(next: ClarificationPreset) {
    setPreset(next); setBusy('rank'); setError(''); setNotice(''); setMessage(''); setRanking(null)
    const current = ++sequence.current
    try {
      const result = await api.rerankClarifications(projectId, chatId, runId, clarificationPresets[next])
      if (sequence.current === current) setRanking(result)
    } catch (reason) {
      if (sequence.current === current) setError(`Ranking unavailable: ${(reason as Error).message}`)
    } finally { if (sequence.current === current) setBusy('') }
  }

  const rankedById = new Map(ranking?.ranked.map((item) => [item.question_id, item]) ?? [])
  const ordered = [...questions].sort((a, b) => {
    const aRank = rankedById.get(a.id)?.rank
    const bRank = rankedById.get(b.id)?.rank
    return (aRank ?? a.priority) - (bRank ?? b.priority) || Number(b.blocking) - Number(a.blocking)
  })

  function toggle(id: string) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id); else next.add(id)
      return next
    })
    setMessage(''); setNotice('')
  }

  function selectAllBlocking() {
    const blocking = ordered.filter((item) => item.blocking).map((item) => item.id)
    setSelectedIds(new Set(blocking))
    setMessage(''); setNotice('')
  }

  async function buildMessage() {
    const selected = ordered.filter((item) => selectedIds.has(item.id))
    if (selected.length === 0) return
    setBusy('message'); setError(''); setNotice('')
    try { setMessage(await api.buildClarificationMessage(selected)); setMessageEditable(false) }
    catch (reason) { setError(`Could not prepare the message: ${(reason as Error).message}`) }
    finally { setBusy('') }
  }

  async function copyMessage() {
    setBusy('copy'); setError('')
    try { await navigator.clipboard.writeText(message); setNotice('Clarification message copied.') }
    catch { setError('Clipboard unavailable. Select and copy the message manually.') }
    finally { setBusy('') }
  }

  if (questions.length === 0) {
    return (
      <section className="questions-panel" aria-label="Clarifying questions">
        <div className="questions-success">
          <Check size={28} aria-hidden />
          <h4>No eligible clarification questions</h4>
          <p>
            BriefReady couldn&apos;t find any eligible clarification questions in this analysis.
            Try running a more detailed analysis or add questions manually.
          </p>
          {onCreateForm && (
            <button type="button" className="secondary-button" onClick={() => onCreateForm([])}>
              <ClipboardList size={14} aria-hidden /> Open manual form builder
            </button>
          )}
        </div>
      </section>
    )
  }

  const blockingCount = ordered.filter((item) => item.blocking).length

  return (
    <section className="questions-panel" aria-label="Clarifying questions">
      <div className="ranking-controls">
        <div className="ranking-focus">
          <Sparkles size={13} aria-hidden className="ranking-icon" />
          <span className="ranking-label">Focus</span>
          <div className="segmented" role="radiogroup" aria-label="Ranking focus">
            {(Object.keys(clarificationPresets) as ClarificationPreset[]).map((name) => (
              <button
                key={name}
                type="button"
                role="radio"
                aria-checked={preset === name}
                disabled={busy === 'rank'}
                className={preset === name ? 'active' : ''}
                onClick={() => void changePreset(name)}
              >{presetLabels[name]}</button>
            ))}
          </div>
        </div>
        <button type="button" className="ghost-button" onClick={selectAllBlocking} disabled={blockingCount === 0}>
          Select all blocking ({blockingCount})
        </button>
      </div>

      {busy === 'rank' && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating ranking…</p>}
      {error && <p role="alert" className="message-banner error-banner">{error}</p>}
      {ranking?.warnings
        .filter((warning) => !warning.startsWith('Zero variance for criteria:'))
        .map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}

      <ol className="question-rank-list">{ordered.map((question, index) => {
        const ranked: RankedClarification | undefined = rankedById.get(question.id)
        const rank = ranked?.rank ?? index + 1
        const priority = ranked?.priority_category ?? (question.priority === 1 ? 'high' : question.priority === 2 ? 'medium' : 'low')
        const selected = selectedIds.has(question.id)
        const expanded = expandedId === question.id
        return (
          <li
            key={question.id}
            ref={(node) => { rowRefs.current[question.id] = node }}
            className={`question-item priority-${priority} ${expanded ? 'expanded' : ''}`}
            style={{ order: rank }}
          >
            <div className="question-row">
              <label className="question-check">
                <input type="checkbox" checked={selected} onChange={() => toggle(question.id)} aria-label={`Select: ${question.question}`} />
              </label>
              <span className="question-rank">{String(rank).padStart(2, '0')}</span>
              <button
                type="button"
                className="question-main"
                onClick={() => setExpandedId(expanded ? null : question.id)}
                aria-expanded={expanded}
              >
                <span className="question-text">{question.question}</span>
                <span className="question-meta">
                  <span className={`priority-pill priority-${priority}`}>{priority === 'high' ? 'High' : priority === 'medium' ? 'Medium' : 'Lower'}</span>
                  {question.blocking && <span className="blocking-badge">Blocks implementation</span>}
                  {ranked && <span className="score-pill">{ranked.score.toFixed(2)}</span>}
                </span>
              </button>
            </div>
            {expanded && (
              <div className="question-detail">
                <p className="question-reason">{question.reason}</p>
                <div className="question-tags">
                  <span>{ambiguityLabel[question.ambiguity]}</span>
                </div>
                {ranked && (
                  <div className="criterion-bars" aria-label="Criterion scores">
                    {Object.entries(ranked.criterion_scores).map(([key, value]) => (
                      <div key={key} className="criterion-bar">
                        <span>{criterionLabels[key] ?? key}</span>
                        <div className="criterion-track"><div className="criterion-fill" style={{ width: `${Math.round(value * 100)}%` }} /></div>
                        <small>{Math.round(value * 100)}</small>
                      </div>
                    ))}
                  </div>
                )}
                {ranked?.explanation && <p className="ranking-explanation">{ranked.explanation}</p>}
                {question.suggested_format && (
                  <p className="suggested-format"><strong>Suggested reply:</strong> {question.suggested_format}</p>
                )}
              </div>
            )}
          </li>
        )
      })}</ol>

      <div className="questions-action-bar">
        <div className="questions-action-count">
          <strong>{selectedIds.size}</strong> of {ordered.length} selected
          {blockingCount > 0 && ` · ${blockingCount} blocking`}
        </div>
        <div className="questions-action-right">
          {onCreateForm && (
            <button
              type="button"
              className="secondary-button"
              onClick={() => onCreateForm(ordered.filter((item) => selectedIds.has(item.id)))}
              disabled={selectedIds.size === 0 || busy !== '' || generatingForm}
            >
              <ClipboardList size={14} aria-hidden /> Customize Before Sharing
            </button>
          )}
          {onGenerateForm && (
            <button
              type="button"
              className="primary-button"
              onClick={() => onGenerateForm(ordered.filter((item) => selectedIds.has(item.id)))}
              disabled={selectedIds.size === 0 || busy !== '' || generatingForm}
            >
              <Sparkles size={14} aria-hidden /> {generatingForm ? 'Generating…' : 'Generate Client Form'}
            </button>
          )}
          <button type="button" className="secondary-button" onClick={() => void buildMessage()} disabled={selectedIds.size === 0 || busy !== '' || generatingForm}>
            {busy === 'message' ? 'Preparing…' : 'Preview client message'}
          </button>
        </div>
      </div>

      {message && (
        <div className="message-preview" role="region" aria-label="Clarification message">
          <div className="message-preview-head">
            <strong>Copy-ready message</strong>
            <div className="message-preview-actions">
              <button type="button" className="secondary-button" onClick={() => setMessageEditable((value) => !value)}>
                <Pencil size={13} /> {messageEditable ? 'Done editing' : 'Edit'}
              </button>
              <button type="button" className="secondary-button" onClick={() => void copyMessage()}>
                <Copy size={13} /> Copy
              </button>
              <button type="button" className="secondary-button" disabled title="Create Gmail draft — connect Gmail inside the chat intake">
                <Mail size={13} /> Create Gmail draft
              </button>
            </div>
          </div>
          <textarea
            aria-label="Clarification message"
            value={message}
            readOnly={!messageEditable}
            onChange={(event) => setMessage(event.target.value)}
          />
          <p className="message-preview-note">Upcoming Feature: Gmail Drafts - Drafts are auto-created by BriefReady in your Gmail. You review and send — BriefReady never sends email.</p>
          {notice && <p className="message-preview-ok">{notice}</p>}
        </div>
      )}
    </section>
  )
}
