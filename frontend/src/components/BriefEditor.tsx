import { useState, type ReactNode } from 'react'
import { Download, Copy } from 'lucide-react'

interface Props {
  content: string
  savedContent: string
  saving: boolean
  conflict?: boolean
  canSave?: boolean
  onChange: (content: string) => void
  onSave: () => void
  onCopy: () => void
  onReload?: () => void
  onDismissConflict?: () => void
  checklist?: ReactNode
}

export function BriefPreview({ content }: { content: string }) {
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
  content, savedContent, saving, conflict, canSave = true,
  onChange, onSave, onCopy, onReload, onDismissConflict, checklist,
}: Props) {
  const [view, setView] = useState<'preview' | 'edit'>('preview')
  const hasUnsavedChanges = savedContent !== content

  function download() {
    const blob = new Blob([content], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'project-brief.md'
    anchor.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className="brief-shell" aria-label="Editable brief">
      {conflict && (
        <div role="alertdialog" aria-labelledby="brief-conflict-title" className="brief-conflict">
          <div>
            <strong id="brief-conflict-title">This brief has been updated elsewhere.</strong>
            <p>Reload the latest content or continue editing.</p>
          </div>
          <div className="brief-conflict-actions">
            <button type="button" className="secondary-button" onClick={onDismissConflict}>Continue editing</button>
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
            <button type="button" onClick={onSave} className="primary-button" disabled={saving || !content.trim() || !canSave || !hasUnsavedChanges}>
              {saving ? 'Saving…' : 'Save brief'}
            </button>
          </div>
        </div>

        {checklist}
      </div>
    </section>
  )
}
