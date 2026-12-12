import { useState } from 'react'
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

function BriefPreview({ content }: { content: string }) {
  const lines = content.split('\n')
  return <div className="brief-preview">{lines.map((line, index) => {
    const trimmed = line.trim()
    if (!trimmed) return <div key={index} className="preview-space" />
    if (trimmed.startsWith('### ')) return <h4 key={index}>{trimmed.slice(4)}</h4>
    if (trimmed.startsWith('## ')) return <h3 key={index}>{trimmed.slice(3)}</h3>
    if (trimmed.startsWith('# ')) return <h2 key={index}>{trimmed.slice(2)}</h2>
    if (/^[-*] /.test(trimmed)) return <p key={index} className="preview-list-item">{trimmed.slice(2)}</p>
    return <p key={index}>{line}</p>
  })}</div>
}

export function BriefEditor({ content, versions, selectedVersion, saving, onChange, onSave, onSelectVersion, onCopy }: Props) {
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

  return (
    <section className="brief-panel" aria-label="Editable brief">
      <div className="brief-panel-header">
        <div><span className="section-kicker">WORKING DOCUMENT</span><h4>Project brief</h4><p>Only confirmed details belong in the brief. Open decisions stay under “To be confirmed.”</p></div>
        <span className="brief-version-badge">Version {(selectedVersion ?? latest) || '—'}</span>
      </div>
      <div className="brief-toolbar">
        <div className="brief-tabs" role="tablist" aria-label="Brief view">
          <button type="button" role="tab" aria-selected={view === 'preview'} onClick={() => setView('preview')}>Preview</button>
          <button type="button" role="tab" aria-selected={view === 'edit'} onClick={() => setView('edit')}>Edit Markdown</button>
        </div>
        <span className={`brief-save-state ${hasUnsavedChanges ? 'unsaved' : ''}`}>{hasUnsavedChanges ? 'Unsaved changes' : 'Saved version'}</span>
      </div>
      {view === 'preview' ? <BriefPreview content={content} /> : <textarea aria-label="Brief Markdown" value={content} onChange={(event) => onChange(event.target.value)} className="brief-textarea" spellCheck="true" />}
      <div className="brief-actions">
        <button type="button" onClick={onCopy} className="secondary-button" disabled={!content.trim()}>Copy brief</button>
        <button type="button" onClick={onSave} className="primary-button" disabled={saving || !content.trim() || !latest || !canCreateVersion}>{saving ? 'Saving…' : selectedVersion !== latest && !hasUnsavedChanges ? 'Restore as new version' : 'Save new version'}</button>
      </div>
      <div className="brief-history">
        <div><h5>Version history</h5><p>Earlier versions remain available. Saving adds a new version.</p></div>
        {versions.length === 0 ? <p className="brief-history-empty">No saved versions yet.</p> : <ul>{versions.map((version) => <li key={version.id}><button type="button" onClick={() => selectVersion(version)} aria-current={selectedVersion === version.version ? 'true' : undefined} className={selectedVersion === version.version ? 'selected' : ''}><span>Version {version.version}</span><small>{version.version === latest ? 'Latest' : 'Saved'}</small></button></li>)}</ul>}
      </div>
    </section>
  )
}
