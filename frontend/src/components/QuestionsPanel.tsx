import type { ClarificationQuestion } from '../types/api'

export function QuestionsPanel({ questions }: { questions: ClarificationQuestion[] }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4" aria-label="Clarification questions">
      <h2 className="text-lg font-semibold">Questions for the client</h2>
      {questions.length === 0 ? <p className="mt-2 text-sm text-slate-500">No questions in this analysis.</p> : (
        <ol className="mt-3 list-inside list-decimal space-y-2 text-sm">
          {questions.map((question) => <li key={question.id}>{question.question} <span className="text-xs text-slate-500">Priority {question.priority}</span></li>)}
        </ol>
      )}
    </section>
  )
}
