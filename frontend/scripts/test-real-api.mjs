/** Run against a local FastAPI instance with ANALYSIS_PROVIDER=mock. */
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const baseUrl = process.env.BRIEFREADY_TEST_API_URL
if (!baseUrl) throw new Error('Set BRIEFREADY_TEST_API_URL to the running backend URL')

const source = readFileSync('src/lib/api.ts', 'utf8')
  .replace("import { mockApi } from './mockApi'", 'const mockApi = {}')
  .replaceAll('import.meta.env', `({VITE_API_BASE_URL: ${JSON.stringify(baseUrl)}, VITE_USE_MOCK_API: 'false'})`)
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { api, isMockMode } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)
assert.equal(isMockMode, false)

const project = await api.createProject({ name: 'Integration bakery' })
assert.ok((await api.listProjects()).some((item) => item.id === project.id))
const chat = await api.createChat(project.id, 'Client request')
assert.equal((await api.listChats(project.id))[0].id, chat.id)
const input = { text: 'Build a modern website quickly.', source_id: 'client_request', project_type: 'software' }
const standaloneResponse = await fetch(`${baseUrl}/api/v1/analyze`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
assert.equal(standaloneResponse.status, 200)
const standalone = await standaloneResponse.json()
assert.equal(standalone.input.text, input.text)
assert.equal(standalone.analysis_status, 'degraded')
const run = await api.createAnalysis(project.id, chat.id, input)
assert.equal(run.response.input.text, input.text)
assert.equal(run.response.analysis_status, 'degraded') // Mock Gemini is disclosed.
assert.deepEqual(run.response.requirements.map((item) => [item.statement, item.status]), standalone.requirements.map((item) => [item.statement, item.status]))
assert.equal((await api.getAnalysis(project.id, chat.id, run.id)).response.analysis_id, run.id)
assert.equal((await api.listAnalyses(project.id, chat.id))[0].id, run.id)
const initial = (await api.listBriefVersions(project.id, chat.id, run.id))[0]
assert.equal(initial.version, 1)
const saved = await api.saveBriefVersion(project.id, chat.id, run.id, `${initial.content}\nClient review pending.`, 1)
assert.equal(saved.version, 2)
assert.deepEqual((await api.listBriefVersions(project.id, chat.id, run.id)).map((item) => item.version), [2, 1])
console.log('Real API adapter workflow passed: project → chat → analysis → brief versions')
