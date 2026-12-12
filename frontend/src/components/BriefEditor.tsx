import { useState } from 'react'
import { Download, Copy, History } from 'lucide-react'
import type { BriefVersion } from '../types/api'

interface Props {
  content: string
  versions: BriefVersion[]
  selectedVersion: number | null
  saving: boolean
  conflict?: boolean
  onChange: (content: string) => void
  onSave: () => void
  onSelectVersion: (version: BriefVersion) => void
  onCopy: () => void
  onReload?: () => void
  onDismissConflict?: () => void
}

function BriefPreview({ content }: { content: string }) {
  const lines = content.split('\n')
  return (
    <div className="brief-preview">
      {lines.map((line, index) => {
        const trimmed = line.trim()
        if (!trimmed) return <div key={index} className="preview-space" />
        if (trimmed.startsWith('### ')) return <h4 key={index}>{trimmed.slice(4)}</h4>
        if (trimmed.startsWith('## ')) return <h3 key={index}>{trimmed.slice(3)}</h3>
        if (trimmed.startsWith('# ')) return <h2 key={index}>{trimmed.slice(2)}</h2>
        if (/^[-*] /.test(trimmed)) return <p key={index} className="preview-list-item">{trimmed.slice(2)}</p>
        return <p key={index}>{line}</p>
      })}
    </div>
  )
}

export function BriefEditor({
  content, versions, selectedVersion, saving, conflict,
  onChange, onSave, onSelectVersion, onCopy, onReload, onDismissConflict,
}: Props) {
  const [view, setView] = useState<'preview' | 'edit'>('preview')
  const latest = versions[0]?.version ?? 0
  const selected = versions.find((version) => version.version === selectedVersion)
  const hasUnsavedChanges = selected ? selected.content !== content : false
  const canCreateVersion = hasUnsavedChanges || (selectedVersion !== null && selectedVersion !== latest)

  function selectVersion(version: BriefVersion) {
    if (hasUnsavedChanges && !window.confirm('Discard your unsaved brief edits and open another version?')) return
    onSelectVersion(version)
    setView('preview')
  }

  function download() {
    const blob = new Blob([content], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `brief-v${selectedVersion ?? (latest || 1)}.md`
    anchor.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className="brief-shell" aria-label="Editable brief">
      {conflict && (
        <div role="alertdialog" aria-labelledby="brief-conflict-title" className="brief-conflict">
          <div>
            <strong id="brief-conflict-title">A newer version exists.</strong>
            <p>Someone (or another tab) saved a new brief version while you were editing. Reload to see it, or keep your draft and try again.</p>
          </div>
          <div className="brief-conflict-actions">
            <button type="button" className="secondary-button" onClick={onDismissConflict}>Keep editing</button>
            <button type="button" className="primary-button" onClick={onReload}>Reload latest</button>
          </div>
        </div>
      )}

      <div className="brief-toolbar">
        <div className="brief-toolbar-left">
          <div className="brief-tabs" role="tablist" aria-label="Brief view">
            <button type="button" role="tab" aria-selected={view === 'preview'} onClick={() => setView('preview')}>Preview</button>
            <button type="button" role="tab" aria-selected={view === 'edit'} onClick={() => setView('edit')}>Markdown</button>
          </div>
          <label className="version-select">
            <span className="sr-only">Version</span>
            <select
              value={selectedVersion ?? ''}
              onChange={(event) => {
                const version = versions.find((item) => item.version === Number(event.target.value))
                if (version) selectVersion(version)
              }}
              disabled={versions.length === 0}
            >
              {versions.length === 0 && <option value="">Draft (unsaved)</option>}
              {versions.map((version) => (
                <option key={version.id} value={version.version}>
                  v{version.version}{version.version === latest ? ' · latest' : ''}
                </option>
              ))}
            </select>
          </label>
        </div>
        <span className={`brief-save-state ${hasUnsavedChanges ? 'unsaved' : ''}`}>
          {hasUnsavedChanges ? '● Unsaved' : '✓ Saved'}
        </span>
      </div>

      <div className="brief-body">
        <div className="brief-editor-pane">
          {view === 'preview' ? <BriefPreview content={content} /> : (
            <textarea aria-label="Brief Markdown" value={content} onChange={(event) => onChange(event.target.value)} className="brief-textarea" spellCheck="true" />
          )}
          <div className="brief-actions">
            <button type="button" onClick={onCopy} className="secondary-button" disabled={!content.trim()}><Copy size={13} /> Copy</button>
            <button type="button" onClick={download} className="secondary-button" disabled={!content.trim()}><Download size={13} /> Download .md</button>
            <button type="button" onClick={onSave} className="primary-button" disabled={saving || !content.trim() || !latest || !canCreateVersion}>
              {saving ? 'Saving…' : selectedVersion !== latest && !hasUnsavedChanges ? 'Restore as new version' : 'Save new version'}
            </button>
          </div>
        </div>

        <aside className="brief-timeline" aria-label="Version history">
          <h4><History size={14} aria-hidden /> Versions</h4>
          {versions.length === 0 ? <p className="muted-note">No saved versions yet. Save above to start the history.</p> : (
            <ol className="timeline-list">
              {versions.map((version) => (
                <li key={version.id} className={selectedVersion === version.version ? 'selected' : ''}>
                  <button type="button" onClick={() => selectVersion(version)}>
                    <span className="timeline-dot" aria-hidden />
                    <div>
                      <strong>v{version.version}</strong>
                      {version.version === latest && <small>latest</small>}
                      <time dateTime={version.created_at}>{new Date(version.created_at).toLocaleString()}</time>
                    </div>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </aside>
      </div>
    </section>
  )
}
