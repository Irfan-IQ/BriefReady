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
      {questions.length === 0 ? <div className="questions-empty"><strong>No clarification questions</strong><p>This analysis found no open decisions to ask the client about.</p></div> : <>
        <div className="ranking-controls">
          <span className="ranking-label">Ranked by TOPSIS</span>
          <div className="preset-buttons" role="group" aria-label="Ranking focus">{(['balanced', 'impact', 'urgency'] as ClarificationPreset[]).map((name) => <button key={name} type="button" onClick={() => void changePreset(name)} aria-pressed={preset === name} disabled={busy !== ''}>{name === 'balanced' ? 'Balanced' : name === 'impact' ? 'Impact' : 'Urgency'}</button>)}</div>
        </div>
        {busy === 'rank' && <p role="status" className="ranking-state"><span className="button-spinner" /> Updating ranking…</p>}
        {error && <p role="alert" className="message-banner error-banner">{error}</p>}
        {ranking?.warnings.map((warning, index) => <p key={index} className="ranking-note">{warning}</p>)}

        <ol className="question-list">{ordered.map((question, index) => {
          const ranked: RankedClarification | undefined = rankedById.get(question.id)
          return <li key={question.id} className="question-row">
            <label className="question-row-main">
              <input type="checkbox" checked={selectedIds.has(question.id)} onChange={() => toggleQuestion(question.id)} disabled={busy === 'message'} />
              <span className="question-rank-num">{ranked?.rank ?? index + 1}.</span>
              <div className="question-row-body">
                <div className="question-row-top">
                  <span className="question-text">{question.question}</span>
                  {ranked && <span className="score-pill" title="TOPSIS score">{ranked.score.toFixed(2)}</span>}
                </div>
                <p className="question-reason">{question.reason}</p>
                <div className="question-tags">
                  <span>{question.ambiguity === 'missing' ? 'Not specified' : question.ambiguity === 'conflict' ? 'Conflicting' : 'Unclear'}</span>
                  {question.blocking && <span className="blocking-tag">Blocks implementation</span>}
                </div>
                {question.suggested_format && <p className="suggested-format">Suggested reply: {question.suggested_format}</p>}
              </div>
            </label>
          </li>
        })}</ol>

        <div className="message-composer">
          <span>{selectedIds.size} selected</span>
          <button type="button" className="primary-button" onClick={() => void createMessage()} disabled={selectedIds.size === 0 || busy !== ''}>{busy === 'message' ? 'Preparing…' : 'Create message'}</button>
        </div>
        {message && <div className="message-preview"><div><strong>Copy-ready message</strong><button type="button" className="secondary-button" onClick={() => void copyMessage()}>Copy</button></div><textarea aria-label="Clarification message" value={message} readOnly />{notice && <p role="status">{notice}</p>}</div>}
      </>}
    </section>
  )
}
