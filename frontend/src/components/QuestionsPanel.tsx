import { useEffect, useRef, useState } from 'react'
import { api } from '../lib/api'
import { clarificationPresets, type ClarificationPreset } from '../lib/clarificationPresets'
import type { ClarificationQuestion } from '../types/api'
import type { ClarificationRankingResult, RankedClarification } from '../types/engines'

interface Props {
  projectId: string
  chatId: string
  runId: string
  questions: ClarificationQuestion[]
}

const criterionNames: Record<string, string> = {
  business_impact: 'Business impact', dependency_blocking: 'Dependency', urgency: 'Urgency',
  scope_ambiguity: 'Scope ambiguity', rework_risk: 'Rework risk',
}

export function QuestionsPanel({ projectId, chatId, runId, questions }: Props) {
  const [preset, setPreset] = useState<ClarificationPreset>('balanced')
  const [ranking, setRanking] = useState<ClarificationRankingResult | null>(null)
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set(questions.map((question) => question.id)))
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState<'rank' | 'message' | ''>(questions.length ? 'rank' : '')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const requestSequence = useRef(0)

  useEffect(() => {
    if (questions.length === 0) return
    const sequence = ++requestSequence.current
    api.rerankClarifications(projectId, chatId, runId, clarificationPresets.balanced)
      .then((result) => { if (requestSequence.current === sequence) setRanking(result) })
      .catch((reason: Error) => { if (requestSequence.current === sequence) setError(`Ranking unavailable: ${reason.message}`) })
      .finally(() => { if (requestSequence.current === sequence) setBusy('') })
    return () => { requestSequence.current += 1 }
  }, [projectId, chatId, runId, questions])

  async function changePreset(next: ClarificationPreset) {
    setPreset(next); setBusy('rank'); setError(''); setNotice(''); setMessage(''); setRanking(null)
    const sequence = ++requestSequence.current
    try {
      const result = await api.rerankClarifications(projectId, chatId, runId, clarificationPresets[next])
      if (requestSequence.current === sequence) setRanking(result)
    } catch (reason) {
      if (requestSequence.current === sequence) setError(`Ranking unavailable: ${(reason as Error).message}`)
    } finally { if (requestSequence.current === sequence) setBusy('') }
  }

  function toggleQuestion(id: string) {
    setSelectedIds((current) => {
      const next = new Set(current)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
    setMessage(''); setNotice('')
  }

  const rankedById = new Map(ranking?.ranked.map((item) => [item.question_id, item]) ?? [])
  const ordered = [...questions].sort((a, b) => {
    const aRank = rankedById.get(a.id)?.rank
    const bRank = rankedById.get(b.id)?.rank
    return (aRank ?? a.priority) - (bRank ?? b.priority) || Number(b.blocking) - Number(a.blocking)
  })

  async function createMessage() {
    const selected = ordered.filter((question) => selectedIds.has(question.id))
    if (selected.length === 0) return
    setBusy('message'); setError(''); setNotice('')
    try { setMessage(await api.buildClarificationMessage(selected)) }
    catch (reason) { setError(`Could not prepare the message: ${(reason as Error).message}`) }
    finally { setBusy('') }
  }

  async function copyMessage() {
    try { await navigator.clipboard.writeText(message); setNotice('Clarification message copied.') }
    catch { setError('Clipboard unavailable. Select and copy the message manually.') }
  }

  return (
    <section className="questions-panel" aria-label="Clarification questions">
      <div className="questions-heading"><div><span className="section-kicker">CLIENT DECISIONS</span><h4>Clarification queue</h4><p>Ask the questions that unblock the brief and delivery plan.</p></div><span className="question-count">{questions.length} {questions.length === 1 ? 'question' : 'questions'}</span></div>

      {questions.length === 0 ? <div className="questions-empty"><strong>No clarification questions</strong><p>This analysis found no open decisions to ask the client about.</p></div> : <>
        <div className="topsis-intro"><div className="topsis-emblem" aria-hidden="true">◇</div><div><span className="topsis-kicker">SMART RANKING</span><h5>TOPSIS</h5><p className="topsis-full-form">Technique for Order Preference by Similarity to Ideal Solution</p><p>Questions are compared across multiple criteria so the most useful decisions rise to the top.</p></div></div>

        <div className="ranking-controls"><div><strong>Ranking focus</strong><p>Choose what matters most for this conversation.</p></div><div className="preset-buttons" role="group" aria-label="Ranking focus">{(['balanced', 'impact', 'urgency'] as ClarificationPreset[]).map((name) => <button key={name} type="button" onClick={() => void changePreset(name)} aria-pressed={preset === name} disabled={busy !== ''}>{name === 'balanced' ? 'Balanced' : name === 'impact' ? 'Business impact' : 'Urgency'}</button>)}</div></div>
        <div className="criteria-strip" aria-label="TOPSIS criteria">{Object.values(criterionNames).map((name) => <span key={name}>{name}</span>)}</div>
        {busy === 'rank' && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating ranking…</p>}
        {error && <p role="alert" className="message-banner error-banner">{error}</p>}
        {ranking?.warnings.map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}
        <p className="ranking-explainer">TOPSIS scores compare these questions within this analysis. A higher score means closer to the preferred mix of criteria.</p>

        <ol className="question-list">{ordered.map((question, index) => {
          const ranked: RankedClarification | undefined = rankedById.get(question.id)
          const category = ranked?.priority_category ?? (question.priority === 1 ? 'high' : question.priority === 2 ? 'medium' : 'low')
          return <li key={question.id} className={`question-card priority-${category}`}>
            <div className="question-rank"><span>{String(ranked?.rank ?? index + 1).padStart(2, '0')}</span><small>{category === 'high' ? 'Highest' : category === 'medium' ? 'Next' : 'Later'}</small></div>
            <div className="question-body"><div className="question-title-row"><label><input type="checkbox" checked={selectedIds.has(question.id)} onChange={() => toggleQuestion(question.id)} disabled={busy === 'message'} /><span>{question.question}</span></label>{ranked && <span className="score-pill" title="Relative TOPSIS score">{ranked.score.toFixed(2)} score</span>}</div><p className="question-reason">{question.reason}</p><div className="question-tags"><span>{question.ambiguity === 'missing' ? 'Not specified' : question.ambiguity === 'conflict' ? 'Conflicting details' : 'Unclear detail'}</span>{question.blocking && <span className="blocking-tag">Blocks implementation</span>}</div>{ranked && <p className="ranking-reason">{ranked.explanation}</p>}{question.suggested_format && <p className="suggested-format"><strong>Suggested reply:</strong> {question.suggested_format}</p>}</div>
          </li>
        })}</ol>

        <div className="message-composer"><div><span className="section-kicker">READY TO ASK</span><h5>Prepare a client message</h5><p>{selectedIds.size} selected · Questions keep their current ranking order. You can review and copy the text below.</p></div><button type="button" className="primary-button" onClick={() => void createMessage()} disabled={selectedIds.size === 0 || busy !== ''}>{busy === 'message' ? 'Preparing…' : 'Create message'}</button></div>
        {message && <div className="message-preview"><div><strong>Copy-ready message</strong><button type="button" className="secondary-button" onClick={() => void copyMessage()}>Copy message</button></div><textarea aria-label="Clarification message" value={message} readOnly />{notice && <p role="status">{notice}</p>}</div>}
      </>}
    </section>
  )
}
