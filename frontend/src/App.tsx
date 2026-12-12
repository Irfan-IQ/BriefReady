import { useEffect, useState } from 'react'
import sample from '../../shared/fixtures/analysis-full-pipeline.json'
import { BriefEditor } from './components/BriefEditor'
import { ActionPlan } from './components/ActionPlan'
import { QuestionsPanel } from './components/QuestionsPanel'
import { RequirementReview } from './components/RequirementReview'
import { StackPanel } from './components/StackPanel'
import { ProjectContextPanel } from './components/ProjectContextPanel'
import { GmailPanel } from './components/GmailPanel'
import { api, isMockMode } from './lib/api'
import type { AnalysisRun, AnalysisRunSummary, BriefVersion, Chat, ClientInput, Project } from './types/api'

function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [projectId, setProjectId] = useState<string | null>(null)
  const [chats, setChats] = useState<Chat[]>([])
  const [chatId, setChatId] = useState<string | null>(null)
  const [runs, setRuns] = useState<AnalysisRunSummary[]>([])
  const [runId, setRunId] = useState<string | null>(null)
  const [run, setRun] = useState<AnalysisRun | null>(null)
  const [versions, setVersions] = useState<BriefVersion[]>([])
  const [draft, setDraft] = useState('')
  const [selectedVersion, setSelectedVersion] = useState<number | null>(null)
  const [projectName, setProjectName] = useState('')
  const [chatTitle, setChatTitle] = useState('')
  const [requestText, setRequestText] = useState(isMockMode ? sample.input.text : '')
  const [projectType, setProjectType] = useState<ClientInput['project_type']>('software')
  const [busy, setBusy] = useState('')
  const [loadingRun, setLoadingRun] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [knowledgeRefresh, setKnowledgeRefresh] = useState(0)

  function selectProject(id: string) {
    if (id === projectId) return
    setProjectId(id); setChats([]); setChatId(null); setRuns([]); setRunId(null); setRun(null)
    setVersions([]); setDraft(''); setSelectedVersion(null); setLoadingRun(false)
  }

  function selectChat(id: string) {
    if (id === chatId) return
    setChatId(id); setRuns([]); setRunId(null); setRun(null)
    setVersions([]); setDraft(''); setSelectedVersion(null); setLoadingRun(false)
  }

  function selectRun(id: string) {
    if (id === runId) return
    setRunId(id); setRun(null); setVersions([]); setDraft(''); setSelectedVersion(null); setLoadingRun(true)
  }

  useEffect(() => {
    let active = true
    api.listProjects().then((items) => {
      if (active) { setProjects(items); setProjectId((current) => current ?? items[0]?.id ?? null) }
    }).catch((reason: Error) => { if (active) setError(reason.message) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    if (projectId) {
      api.listChats(projectId).then((items) => {
        if (active) { setChats(items); setChatId(items[0]?.id ?? null) }
      }).catch((reason: Error) => { if (active) setError(reason.message) })
    }
    return () => { active = false }
  }, [projectId])

  useEffect(() => {
    let active = true
    if (projectId && chatId) {
      api.listAnalyses(projectId, chatId).then((items) => {
        if (active) { setRuns(items); setRunId(items[0]?.id ?? null); setLoadingRun(!!items[0]) }
      }).catch((reason: Error) => { if (active) setError(reason.message) })
    }
    return () => { active = false }
  }, [projectId, chatId])

  useEffect(() => {
    let active = true
    if (projectId && chatId && runId) {
      Promise.all([api.getAnalysis(projectId, chatId, runId), api.listBriefVersions(projectId, chatId, runId)])
        .then(([loadedRun, savedVersions]) => {
          if (active) {
            setRun(loadedRun)
            setVersions(savedVersions)
            setDraft(savedVersions[0]?.content ?? loadedRun.response.brief_markdown)
            setSelectedVersion(savedVersions[0]?.version ?? null)
            setRequestText(loadedRun.response.input.text)
            setProjectType(loadedRun.response.input.project_type)
          }
        })
        .catch((reason: Error) => { if (active) setError(reason.message) })
        .finally(() => { if (active) setLoadingRun(false) })
    }
    return () => { active = false }
  }, [projectId, chatId, runId])

  async function createProject(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectName.trim()) return
    setBusy('project'); setError(''); setNotice('')
    try {
      const created = await api.createProject(projectName)
      setProjects(await api.listProjects())
      selectProject(created.id)
      setProjectName('')
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function createChat(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !chatTitle.trim()) return
    setBusy('chat'); setError(''); setNotice('')
    try {
      const created = await api.createChat(projectId, chatTitle)
      setChats(await api.listChats(projectId))
      selectChat(created.id)
      setChatTitle('')
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function submitAnalysis(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !chatId || !requestText.trim()) return
    setBusy('analysis'); setError(''); setNotice('')
    try {
      const created = await api.createAnalysis(projectId, chatId, { text: requestText, source_id: 'client_request', project_type: projectType })
      setRuns(await api.listAnalyses(projectId, chatId))
      selectRun(created.id)
      setKnowledgeRefresh((value) => value + 1)
      setNotice('Analysis saved with brief version 1.')
    } catch (reason) { setError((reason as Error).message) }
    finally { setBusy('') }
  }

  async function saveBrief() {
    if (!projectId || !chatId || !runId || !versions[0]) return
    setBusy('brief'); setError(''); setNotice('')
    try {
      const created = await api.saveBriefVersion(projectId, chatId, runId, draft, versions[0].version)
      setVersions(await api.listBriefVersions(projectId, chatId, runId))
      setSelectedVersion(created.version)
      setKnowledgeRefresh((value) => value + 1)
      setNotice(`Saved brief version ${created.version}.`)
    } catch (reason) {
      setError((reason as Error).message)
      setVersions(await api.listBriefVersions(projectId, chatId, runId).catch(() => versions))
    } finally { setBusy('') }
  }

  async function copyBrief() {
    setError('')
    try { await navigator.clipboard.writeText(draft); setNotice('Brief copied to clipboard.') }
    catch { setError('Clipboard unavailable. Select and copy the brief text manually.') }
  }

  async function handleGmailImport(importedRunId: string, importedChatId: string) {
    if (!projectId) return
    setRuns(await api.listAnalyses(projectId, importedChatId))
    if (runId === importedRunId) setRun(await api.getAnalysis(projectId, importedChatId, importedRunId))
    else selectRun(importedRunId)
    setNotice('Gmail analysis is ready for review.')
    setKnowledgeRefresh((value) => value + 1)
  }

  const selectedProject = projects.find((item) => item.id === projectId)
  const selectedChat = chats.find((item) => item.id === chatId)
  const analysisWarnings = run ? Array.from(new Set([
    ...run.response.warnings,
    ...run.response.extractor_results.flatMap((item) => item.warnings),
  ].filter(Boolean))) : []

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-block">
          <h1 className="wordmark"><span>Brief</span><strong>Ready</strong></h1>
        </div>
        <nav aria-label="Workspace navigation" className="workspace-nav">
          <section className="nav-section">
            <div className="nav-heading"><h2>Projects</h2><span>{projects.length}</span></div>
            {projects.length === 0 && <p className="nav-empty">No projects yet.</p>}
            <ul className="nav-list">{projects.map((item) => <li key={item.id}><button type="button" onClick={() => selectProject(item.id)} aria-current={projectId === item.id ? 'page' : undefined} className={`nav-item ${projectId === item.id ? 'active' : ''}`}><span>{item.name}</span></button></li>)}</ul>
            <form onSubmit={createProject} className="nav-create-form">
              <input aria-label="New project name" value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="New project" maxLength={120} />
              <button type="submit" disabled={!!busy || !projectName.trim()} aria-label="Create project">+</button>
            </form>
          </section>
          {projectId && <section className="nav-section">
            <div className="nav-heading"><h2>Chats</h2><span>{chats.length}</span></div>
            {chats.length === 0 && <p className="nav-empty">No chats yet.</p>}
            <ul className="nav-list">{chats.map((item) => <li key={item.id}><button type="button" onClick={() => selectChat(item.id)} aria-current={chatId === item.id ? 'page' : undefined} className={`nav-item ${chatId === item.id ? 'active' : ''}`}><span>{item.title}</span></button></li>)}</ul>
            <form onSubmit={createChat} className="nav-create-form">
              <input aria-label="New conversation title" value={chatTitle} onChange={(event) => setChatTitle(event.target.value)} placeholder="New chat" maxLength={120} />
              <button type="submit" disabled={!!busy || !chatTitle.trim()} aria-label="Create conversation">+</button>
            </form>
          </section>}
        </nav>
        <div className="sidebar-footer"><span className="connection-dot" /><span>{isMockMode ? 'Offline sample' : 'Connected'}</span></div>
      </aside>

      <main className="main-content">
        <div className="content-wrap">
          <div className="breadcrumb">{selectedProject?.name ?? 'No project'}{selectedChat && <><span>/</span>{selectedChat.title}</>}</div>

          {error && <div role="alert" className="message-banner error-banner">{error}</div>}
          {notice && <div role="status" className="message-banner success-banner">{notice}</div>}
          {!projectId && <div className="empty-card"><h3>Start with a project</h3><p>Create a project in the sidebar to organise client requests and briefs.</p></div>}
          {projectId && !chatId && <div className="empty-card"><h3>Start a conversation</h3><p>Add a chat for {selectedProject?.name} to analyse a client request.</p></div>}

          {projectId && <div className="project-tools">
            <ProjectContextPanel key={projectId} projectId={projectId} refreshKey={`${projectId}-${knowledgeRefresh}`} />
            <GmailPanel key={`gmail-${projectId}-${chatId}-${runId}`} projectId={projectId} chatId={chatId} runId={runId} projectType={projectType} onImported={handleGmailImport} />
          </div>}
          {chatId && <div className="workspace-content">
            <form onSubmit={submitAnalysis} className="intake-card">
              <textarea id="client-request" value={requestText} onChange={(event) => setRequestText(event.target.value)} placeholder="Paste a client email, meeting note, or project request…" />
              <div className="intake-actions">
                <label className="project-type-field"><select value={projectType} onChange={(event) => setProjectType(event.target.value as ClientInput['project_type'])}><option value="software">Software</option><option value="other">Other</option><option value="unknown">Unknown</option></select></label>
                <button type="submit" className="primary-button" disabled={!!busy || !requestText.trim()}>{busy === 'analysis' ? <><span className="button-spinner" /> Analysing…</> : 'Analyse'}</button>
              </div>
              {isMockMode && <p className="sample-note">Sample mode — the prefilled request shows a full example analysis.</p>}
            </form>

            <section className="history-section" aria-labelledby="history-heading">
              <div className="section-heading"><h3 id="history-heading">Analyses</h3><span className="section-meta">{runs.length} {runs.length === 1 ? 'run' : 'runs'}</span></div>
              {runs.length === 0 ? <div className="history-empty">No analyses yet.</div> : <div className="run-list">{runs.map((item) => <button key={item.id} type="button" onClick={() => selectRun(item.id)} aria-pressed={runId === item.id} className={`run-card ${runId === item.id ? 'selected' : ''}`}><span className="run-card-copy"><strong>{item.input_preview}</strong><small>{runId === item.id ? 'Open' : 'View'}</small></span><span className="run-card-chevron">›</span></button>)}</div>}
            </section>

            {loadingRun && <div role="status" className="loading-card"><span className="button-spinner" /> Loading analysis…</div>}
            {run && <section className="turn" aria-label="Analysis turn">
              <div className="user-bubble">{run.response.input.text}</div>
              <div className="assistant-block">
                <div className="assistant-status">
                  <span className={`result-status ${run.response.analysis_status === 'degraded' ? 'degraded' : ''}`}>{run.response.analysis_status === 'degraded' ? 'Needs review' : 'Complete'}</span>
                  <span>Analysis of your request</span>
                </div>
                {(run.response.analysis_status === 'degraded' || analysisWarnings.length > 0) && <div role="status" className="analysis-warning-card"><div><span className="warning-icon" aria-hidden="true">!</span><div><strong>Review before using this analysis</strong><p>{run.response.analysis_status === 'degraded' ? 'Some analysis steps were incomplete.' : 'The analysis completed with notes to review.'}</p></div></div>{analysisWarnings.length > 0 && <ul>{analysisWarnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>}</div>}
                <details open className="panel-fold"><summary>Requirement review</summary><div className="panel-fold-body"><RequirementReview analysis={run.response} /></div></details>
                <details open className="panel-fold"><summary>Brief{selectedVersion ? ` · v${selectedVersion}` : ''}</summary><div className="panel-fold-body"><BriefEditor content={draft} versions={versions} selectedVersion={selectedVersion} saving={busy === 'brief'} onChange={setDraft} onSave={saveBrief} onSelectVersion={(version) => { setDraft(version.content); setSelectedVersion(version.version) }} onCopy={copyBrief} /></div></details>
                <details className="panel-fold"><summary>Clarifying questions{run.response.questions?.length ? ` · ${run.response.questions.length}` : ''}</summary><div className="panel-fold-body"><QuestionsPanel key={run.id} projectId={projectId!} chatId={run.chat_id} runId={run.id} questions={run.response.questions} /></div></details>
                <details className="panel-fold"><summary>Action plan{run.response.tasks?.length ? ` · ${run.response.tasks.length}` : ''}</summary><div className="panel-fold-body"><ActionPlan key={`plan-${run.id}`} projectId={projectId!} chatId={run.chat_id} runId={run.id} tasks={run.response.tasks} questions={run.response.questions} /></div></details>
                {run.response.input.project_type === 'software' && <details className="panel-fold"><summary>Stack recommendation{run.response.stack_candidates?.length ? ` · ${run.response.stack_candidates.length}` : ''}</summary><div className="panel-fold-body"><StackPanel key={`stack-${run.id}`} projectId={projectId!} chatId={run.chat_id} runId={run.id} candidates={run.response.stack_candidates} /></div></details>}
              </div>
            </section>}
          </div>}
        </div>
      </main>
    </div>
  )
}

export default App
