import type { AnalysisResponse, RequirementStatus } from '../types/api'

const statuses: { key: RequirementStatus; title: string; color: string }[] = [
  { key: 'confirmed', title: 'Confirmed', color: 'border-emerald-300 bg-emerald-50' },
  { key: 'unclear', title: 'Unclear', color: 'border-amber-300 bg-amber-50' },
  { key: 'missing', title: 'Missing', color: 'border-slate-300 bg-slate-50' },
]

export function RequirementReview({ analysis }: { analysis: AnalysisResponse }) {
  return (
    <section aria-label="Requirement review" className="grid gap-4 lg:grid-cols-2">
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="text-lg font-semibold">Original client request</h2>
        <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-slate-700">{analysis.input.text}</p>
        <p className="mt-4 text-xs text-slate-500">Evidence offsets refer to this original text.</p>
      </div>
      <div className="space-y-4">
        {statuses.map(({ key, title, color }) => {
          const items = analysis.requirements.filter((item) => item.status === key)
          return (
            <section key={key} className={`rounded-lg border p-4 ${color}`}>
              <h2 className="font-semibold">{title} <span className="text-sm font-normal">({items.length})</span></h2>
              {items.length === 0 && <p className="mt-2 text-sm text-slate-500">No items.</p>}
              <ul className="mt-2 space-y-3">
                {items.map((item) => (
                  <li key={item.id} className="rounded border border-slate-200 bg-white p-3 text-sm">
                    <p className="font-medium">{item.statement}</p>
                    <p className="mt-1 text-xs text-slate-500">{item.category} · confidence {Math.round(item.confidence * 100)}%</p>
                    {item.evidence.map((evidence, index) => (
                      <blockquote key={`${item.id}-${index}`} className="mt-2 border-l-2 border-slate-300 pl-2 text-slate-600">
                        “{evidence.quote}” <span className="text-xs">[{evidence.start}, {evidence.end})</span>
                      </blockquote>
                    ))}
                    {item.evidence.length === 0 && <p className="mt-2 text-xs text-slate-500">No source phrase; decision not stated.</p>}
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>
    </section>
  )
}
