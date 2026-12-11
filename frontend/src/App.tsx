import { useState } from 'react'
import mockAnalysis from '../../shared/fixtures/analysis-website.json'
import type { AnalysisResponse } from './types/api'

const example = mockAnalysis as AnalysisResponse

function App() {
  const [request, setRequest] = useState(example.input.text)
  const [showExample, setShowExample] = useState(false)

  return (
    <main className="mx-auto max-w-4xl p-6 text-slate-900">
      <header className="mb-8 border-b border-slate-200 pb-5">
        <h1 className="text-3xl font-semibold">BriefReady</h1>
        <p className="mt-2 text-slate-600">Turn vague client requests into evidence-backed project briefs.</p>
      </header>
      <label htmlFor="request" className="block font-medium">Client request</label>
      <textarea id="request" className="mt-2 h-40 w-full rounded border border-slate-300 p-3" value={request} onChange={(event) => setRequest(event.target.value)} />
      <button className="mt-3 rounded bg-slate-900 px-4 py-2 text-white" onClick={() => setShowExample(true)} type="button">
        View sample analysis
      </button>
      <p className="mt-2 text-sm text-slate-500">Sample data only. Analysis API is planned for a later phase.</p>
      {showExample && (
        <section className="mt-8 space-y-6" aria-label="Sample analysis">
          <div>
            <h2 className="text-xl font-semibold">Requirements</h2>
            <ul className="mt-2 space-y-2">
              {example.requirements.map((item) => (
                <li key={item.id} className="rounded border border-slate-200 p-3">
                  <span className="mr-2 text-xs font-bold uppercase text-slate-500">{item.status}</span>{item.statement}
                  {item.evidence.map((source) => <blockquote key={`${source.start}-${source.end}`} className="mt-1 border-l-2 pl-2 text-sm text-slate-600">“{source.quote}”</blockquote>)}
                </li>
              ))}
            </ul>
          </div>
          <div>
            <h2 className="text-xl font-semibold">Questions for the client</h2>
            <ol className="mt-2 list-inside list-decimal">{example.questions.map((item) => <li key={item.id}>{item.question}</li>)}</ol>
          </div>
        </section>
      )}
    </main>
  )
}

export default App
