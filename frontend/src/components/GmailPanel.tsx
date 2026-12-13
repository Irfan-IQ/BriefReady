import { useEffect, useState } from 'react'
import { isMockMode } from '../lib/api'
import { useApi } from '../lib/hooks'
import { useAnalysisLoading } from './analysisLoadingContext'
import type { ClientInput } from '../types/api'
import type { GmailConnectionStatus, GmailEmailDetail, GmailEmailPage, GmailEmailSummary, GmailReplyPreview, GmailThreadDetail } from '../types/gmail'

interface Props {
  projectId: string
  chatId: string | null
  runId: string | null
  projectType: ClientInput['project_type']
  onImported: (runId: string, chatId: string) => Promise<void>
}

export function GmailPanel({ projectId, chatId, runId, projectType, onImported }: Props) {
  const api = useApi()
  const analysisLoading = useAnalysisLoading()
  const [status, setStatus] = useState<GmailConnectionStatus | null>(null)
  const [available, setAvailable] = useState(true)
  const [query, setQuery] = useState('')
  const [page, setPage] = useState<GmailEmailPage | null>(null)
  const [selected, setSelected] = useState<GmailEmailSummary | null>(null)
  const [detail, setDetail] = useState<GmailEmailDetail | GmailThreadDetail | null>(null)
  const [sourceType, setSourceType] = useState<'message' | 'thread'>('message')
  const [preview, setPreview] = useState<GmailReplyPreview | null>(null)
  const [draftId, setDraftId] = useState('')
  const [draftKey, setDraftKey] = useState('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState(() => {
    const callback = new URLSearchParams(window.location.search).get('gmail')
    return callback === 'connected' ? 'Gmail connected. Select a message to import.' : callback === 'denied' ? 'Gmail connection was cancelled.' : ''
  })

  useEffect(() => {
    let active = true
    api.gmailStatus().then((value) => { if (active) { setStatus(value); setAvailable(true) } })
      .catch((reason: Error) => { if (active) { setAvailable(false); setError(reason.message) } })
    const callback = new URLSearchParams(window.location.search).get('gmail')
    if (callback) {
      const url = new URL(window.location.href); url.searchParams.delete('gmail'); window.history.replaceState(null, '', url)
    }
    return () => { active = false }
  }, [api])

  async function loadMessages(search = query, token?: string) {
    setBusy('list'); setError('')
    try { setPage(await api.gmailMessages(search, token)); setSelected(null); setDetail(null) }
    catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function connect() {
    setBusy('connect'); setError('')
    try { window.location.assign(await api.gmailConnect()) }
    catch (reason) { setError((reason as Error).message); setBusy('') }
  }

  async function disconnect() {
    setBusy('disconnect'); setError('')
    try { setStatus(await api.gmailDisconnect()); setPage(null); setDetail(null); setSelected(null); setPreview(null); setNotice('Gmail disconnected.') }
    catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function selectMessage(message: GmailEmailSummary, type: 'message' | 'thread') {
    setSelected(message); setSourceType(type); setDetail(null); setError(''); setBusy('detail')
    try { setDetail(type === 'message' ? await api.gmailMessage(message.id) : await api.gmailThread(message.thread_id)) }
    catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function importSelection() {
    if (!selected || !chatId) return
    setBusy('import'); setError(''); setNotice(''); analysisLoading.start()
    try {
      const result = await api.gmailImport({ project_id: projectId, chat_id: chatId, source_type: sourceType, source_id: sourceType === 'message' ? selected.id : selected.thread_id, project_type: projectType })
      const path = `/app/p/${projectId}/c/${chatId}/r/${result.analysis.id}`
      analysisLoading.complete(path)
      await onImported(result.analysis.id, chatId)
      setNotice(result.imported ? 'Email imported and analysed.' : 'This email was already imported. Opened its saved analysis.')
    } catch (reason) { setError((reason as Error).message); analysisLoading.fail() }
    finally { setBusy('') }
  }

  async function buildPreview() {
    if (!chatId || !runId) return
    setBusy('preview'); setError(''); setDraftId(''); setDraftKey('')
    try { setPreview(await api.gmailReplyPreview(projectId, chatId, runId)) }
    catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function saveDraft() {
    if (!preview) return
    setBusy('draft'); setError('')
    const key = draftKey || crypto.randomUUID()
    if (!draftKey) setDraftKey(key)
    try {
      const result = draftId ? await api.gmailUpdateDraft(draftId, preview) : await api.gmailCreateDraft(preview, key)
      setDraftId(result.draft_id)
      setNotice(result.created ? 'Draft created in Gmail for review.' : 'Draft saved in Gmail for review.')
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  return <section className="card tool-panel" aria-labelledby="gmail-heading">
    <div className="tool-panel-head"><h3 id="gmail-heading">Gmail</h3>{status?.connected ? <span className="tool-panel-sub">{status.email}</span> : <span className="tool-panel-sub">Optional connector</span>}</div>
    {error && <p role="alert" className="message-banner error-banner">{error}</p>}
    {notice && <p role="status" className="message-banner success-banner">{notice}</p>}
    {isMockMode ? <p className="phase-help">Gmail is available when the backend API is enabled.</p> : !available ? <p className="phase-help">Gmail is unavailable. Configure the optional connector on the backend to use it.</p> : !status ? <p role="status">Checking Gmail connection…</p> : !status.connected ? <button type="button" className="primary-button" disabled={!!busy} onClick={connect}>{busy === 'connect' ? 'Connecting…' : 'Connect Gmail'}</button> : <div className="gmail-workspace">
      <div className="phase-actions"><span>Connected as {status.email}</span><button type="button" className="secondary-button" disabled={!!busy} onClick={disconnect}>Disconnect</button></div>
      <form className="gmail-search" onSubmit={(event) => { event.preventDefault(); void loadMessages() }}><label htmlFor="gmail-query">Search mail</label><div><input id="gmail-query" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Gmail search, or leave blank for recent mail" /><button type="submit" className="secondary-button" disabled={!!busy}>Search</button></div></form>
      {!page && <button type="button" className="secondary-button" disabled={!!busy} onClick={() => void loadMessages('')}>Load recent mail</button>}
      {busy === 'list' && <p role="status">Loading messages…</p>}
      {page && <div className="gmail-list">{page.messages.length === 0 ? <p>No messages found.</p> : page.messages.map((message) => <article key={message.id} className="gmail-item"><strong>{message.subject || '(No subject)'}</strong><small>{message.sender_name || message.sender_email} · {message.timestamp ? new Date(message.timestamp).toLocaleDateString() : 'Date unavailable'}{message.has_attachments ? ' · Has attachments' : ''}</small><p>{message.snippet}</p><div className="phase-actions"><button type="button" className="secondary-button" disabled={!!busy} onClick={() => void selectMessage(message, 'message')}>View message</button><button type="button" className="secondary-button" disabled={!!busy} onClick={() => void selectMessage(message, 'thread')}>View thread</button></div></article>)}{page.next_page_token && <button type="button" className="secondary-button" disabled={!!busy} onClick={() => void loadMessages(query, page.next_page_token!)}>Next page</button>}</div>}
      {busy === 'detail' && <p role="status">Loading selected mail…</p>}
      {detail && selected && <div className="gmail-detail"><h4>{sourceType === 'thread' ? 'Selected thread' : 'Selected message'}: {selected.subject}</h4>{'messages' in detail ? detail.messages.map((message) => <div key={message.id}><strong>{message.sender_email}</strong><pre>{message.body_text}</pre></div>) : <pre>{detail.body_text}</pre>}<button type="button" className="primary-button" disabled={!chatId || !!busy} onClick={() => void importSelection()}>{busy === 'import' ? 'Importing…' : `Import ${sourceType} into this conversation`}</button>{!chatId && <p>Create a conversation before importing.</p>}</div>}
      {runId && chatId && <div className="gmail-reply"><h4>Clarification reply</h4><p>Create a Gmail draft from the selected saved analysis.</p><button type="button" className="secondary-button" disabled={!!busy} onClick={() => void buildPreview()}>{busy === 'preview' ? 'Preparing…' : 'Preview reply'}</button>{preview && <div><p><strong>To:</strong> {preview.recipient}<br /><strong>Subject:</strong> {preview.subject}</p><label htmlFor="gmail-reply-body">Reply body</label><textarea id="gmail-reply-body" className="phase-textarea" value={preview.body} onChange={(event) => { setPreview({ ...preview, body: event.target.value }); if (!draftId) setDraftKey('') }} /><div className="phase-actions"><button type="button" className="primary-button" disabled={!!busy || !preview.body.trim()} onClick={() => void saveDraft()}>{busy === 'draft' ? 'Saving…' : draftId ? 'Update Gmail draft' : 'Create Gmail draft'}</button>{draftId && <a href="https://mail.google.com/mail/u/0/#drafts" target="_blank" rel="noreferrer">Review in Gmail</a>}</div></div>}</div>}
    </div>}
  </section>
}
