import { useEffect, useState } from 'react'
import sample from '../../shared/fixtures/analysis-website.json'
import { BriefEditor } from './components/BriefEditor'
import { QuestionsPanel } from './components/QuestionsPanel'
import { RequirementReview } from './components/RequirementReview'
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
  const [requestText, setRequestText] = useState(sample.input.text)
  const [projectType, setProjectType] = useState<ClientInput['project_type']>('software')
  const [busy, setBusy] = useState('')
  const [loadingRun, setLoadingRun] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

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

  const selectedProject = projects.find((item) => item.id === projectId)
  const selectedChat = chats.find((item) => item.id === chatId)

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:flex">
      <aside className="border-b border-slate-200 bg-white p-5 lg:min-h-screen lg:w-72 lg:border-b-0 lg:border-r">
        <div className="mb-8">
          <h1 className="text-2xl font-bold">BriefReady</h1>
          <p className="mt-1 text-sm text-slate-500">Evidence-backed project briefs</p>
          <span className="mt-2 inline-block rounded bg-slate-100 px-2 py-1 text-xs">{isMockMode ? 'Offline sample mode' : 'Connected API'}</span>
        </div>
        <nav aria-label="Workspace navigation" className="space-y-7">
          <section>
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Projects</h2>
            <ul className="space-y-1">{projects.map((item) => <li key={item.id}><button type="button" onClick={() => selectProject(item.id)} className={`w-full rounded px-3 py-2 text-left text-sm ${projectId === item.id ? 'bg-slate-900 text-white' : 'hover:bg-slate-100'}`}>{item.name}</button></li>)}</ul>
            <form onSubmit={createProject} className="mt-3 flex gap-2">
              <input aria-label="New project name" value={projectName} onChange={(event) => setProjectName(event.target.value)} placeholder="New project" maxLength={120} className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm" />
              <button disabled={!!busy || !projectName.trim()} className="rounded border border-slate-300 px-2 text-sm disabled:opacity-50">Add</button>
            </form>
          </section>
          {projectId && <section>
            <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">Chats</h2>
            <ul className="space-y-1">{chats.map((item) => <li key={item.id}><button type="button" onClick={() => selectChat(item.id)} className={`w-full rounded px-3 py-2 text-left text-sm ${chatId === item.id ? 'bg-slate-200 font-medium' : 'hover:bg-slate-100'}`}>{item.title}</button></li>)}</ul>
            <form onSubmit={createChat} className="mt-3 flex gap-2">
              <input aria-label="New chat title" value={chatTitle} onChange={(event) => setChatTitle(event.target.value)} placeholder="New chat" maxLength={120} className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm" />
              <button disabled={!!busy || !chatTitle.trim()} className="rounded border border-slate-300 px-2 text-sm disabled:opacity-50">Add</button>
            </form>
          </section>}
        </nav>
      </aside>

      <main className="min-w-0 flex-1 p-5 lg:p-8">
        <header className="mb-6">
          <p className="text-sm text-slate-500">{selectedProject?.name ?? 'No project'} / {selectedChat?.title ?? 'No chat'}</p>
          <h2 className="mt-1 text-2xl font-semibold">Analysis workspace</h2>
        </header>
        {error && <div role="alert" className="mb-4 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</div>}
        {notice && <div role="status" className="mb-4 rounded border border-emerald-300 bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</div>}
        {!projectId && <p className="rounded border border-slate-200 bg-white p-6">Create a project to get started.</p>}
        {projectId && !chatId && <p className="rounded border border-slate-200 bg-white p-6">Create a chat for this project.</p>}
        {chatId && <div className="space-y-6">
          <form onSubmit={submitAnalysis} className="rounded-lg border border-slate-200 bg-white p-4">
            <label htmlFor="client-request" className="font-semibold">Paste a client request</label>
            <textarea id="client-request" value={requestText} onChange={(event) => setRequestText(event.target.value)} className="mt-2 h-36 w-full rounded border border-slate-300 p-3 text-sm" />
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <label className="text-sm">Project type <select value={projectType} onChange={(event) => setProjectType(event.target.value as ClientInput['project_type'])} className="ml-2 rounded border border-slate-300 px-2 py-1"><option value="software">Software</option><option value="other">Other</option><option value="unknown">Unknown</option></select></label>
              <button disabled={!!busy || !requestText.trim()} className="rounded bg-slate-900 px-4 py-2 text-sm text-white disabled:opacity-50">{busy === 'analysis' ? 'Analyzing…' : 'Analyze and save'}</button>
            </div>
            {isMockMode && <p className="mt-2 text-xs text-slate-500">The prefilled bakery request has a complete sample response. Other text is saved without invented findings.</p>}
          </form>
          {runs.length > 0 && <section className="rounded-lg border border-slate-200 bg-white p-4"><h2 className="font-semibold">Saved analyses</h2><ul className="mt-2 flex flex-wrap gap-2">{runs.map((item) => <li key={item.id}><button type="button" onClick={() => selectRun(item.id)} className={`max-w-64 truncate rounded border px-3 py-2 text-sm ${runId === item.id ? 'border-slate-900 bg-slate-100' : 'border-slate-300'}`}>{item.input_preview}</button></li>)}</ul></section>}
          {loadingRun && <p role="status" className="text-sm">Loading saved analysis…</p>}
          {run && <>
            {run.response.analysis_status === 'degraded' && <p role="status" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm font-medium">Analysis is incomplete. Review the warnings before using this brief.</p>}
            {run.response.warnings.map((warning, index) => <p key={`analysis-${index}`} className="rounded border border-amber-200 bg-amber-50 p-3 text-sm">{warning}</p>)}
            {run.response.extractor_results.flatMap((item) => item.warnings).map((warning, index) => <p key={index} className="rounded border border-amber-200 bg-amber-50 p-3 text-sm">{warning}</p>)}
            <RequirementReview analysis={run.response} />
            <div className="grid gap-4 xl:grid-cols-2">
              <BriefEditor content={draft} versions={versions} selectedVersion={selectedVersion} saving={busy === 'brief'} onChange={setDraft} onSave={saveBrief} onSelectVersion={(version) => { setDraft(version.content); setSelectedVersion(version.version) }} onCopy={copyBrief} />
              <QuestionsPanel questions={run.response.questions} />
            </div>
          </>}
        </div>}
      </main>
    </div>
  )
}

export default App
