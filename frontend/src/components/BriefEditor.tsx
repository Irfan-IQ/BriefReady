import type { BriefVersion } from '../types/api'

interface Props {
  content: string
  versions: BriefVersion[]
  selectedVersion: number | null
  saving: boolean
  onChange: (content: string) => void
  onSave: () => void
  onSelectVersion: (version: BriefVersion) => void
  onCopy: () => void
}

export function BriefEditor({ content, versions, selectedVersion, saving, onChange, onSave, onSelectVersion, onCopy }: Props) {
  const latest = versions[0]?.version ?? 0
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4" aria-label="Editable brief">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold">Brief</h2>
          <p className="text-xs text-slate-500">Latest saved version: {latest || 'none'}{selectedVersion && selectedVersion !== latest ? ` · Viewing version ${selectedVersion}` : ''}</p>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={onCopy} className="rounded border border-slate-300 px-3 py-2 text-sm">Copy</button>
          <button type="button" onClick={onSave} disabled={saving || !content.trim() || !latest} className="rounded bg-slate-900 px-3 py-2 text-sm text-white disabled:opacity-50">
            {saving ? 'Saving…' : 'Save new version'}
          </button>
        </div>
      </div>
      <textarea aria-label="Brief Markdown" value={content} onChange={(event) => onChange(event.target.value)} className="mt-3 h-64 w-full rounded border border-slate-300 p-3 font-mono text-sm" />
      <p className="mt-2 text-xs text-slate-500">Saving creates a new version. Previous versions stay available.</p>
      <h3 className="mt-5 font-medium">Saved versions</h3>
      <ul className="mt-2 flex flex-wrap gap-2">
        {versions.map((version) => (
          <li key={version.id}>
            <button type="button" onClick={() => onSelectVersion(version)} className={`rounded border px-3 py-1 text-sm ${selectedVersion === version.version ? 'border-slate-900 bg-slate-100' : 'border-slate-300'}`}>
              Version {version.version}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
