import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const storage = new Map()
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
}

const fixture = JSON.parse(readFileSync('../shared/fixtures/analysis-website.json', 'utf8').replace(/^\uFEFF/, ''))
const source = readFileSync('src/lib/mockApi.ts', 'utf8').replace(
  "import fixture from '../../../shared/fixtures/analysis-website.json'",
  `const fixture = ${JSON.stringify(fixture)}`,
)
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const moduleUrl = `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
const { mockApi } = await import(moduleUrl)

const project = await mockApi.createProject('Bakery')
assert.equal((await mockApi.listProjects())[0].id, project.id)
const chat = await mockApi.createChat(project.id, 'Request')
assert.equal((await mockApi.listChats(project.id))[0].id, chat.id)
const input = {
  text: 'We need a modern website for our bakery. It should have a menu, online ordering, and a contact page. Please launch by March 15. We can provide photos, but need you to write the copy.',
  source_id: 'client_request',
  project_type: 'software',
}
const run = await mockApi.createAnalysis(project.id, chat.id, input)
assert.equal((await mockApi.getAnalysis(project.id, chat.id, run.id)).response.input.text, input.text)
assert.ok(run.response.requirements.some((item) => item.status === 'confirmed'))
assert.equal((await mockApi.listAnalyses(project.id, chat.id)).length, 1)
const initial = (await mockApi.listBriefVersions(project.id, chat.id, run.id))[0]
assert.equal(initial.version, 1)
const updated = await mockApi.saveBriefVersion(project.id, chat.id, run.id, `${initial.content}\nEdited.`, 1)
assert.equal(updated.version, 2)
assert.deepEqual((await mockApi.listBriefVersions(project.id, chat.id, run.id)).map((item) => item.version), [2, 1])
await assert.rejects(() => mockApi.saveBriefVersion(project.id, chat.id, run.id, 'Stale overwrite', 1), /newer version/)
assert.equal((await mockApi.listBriefVersions(project.id, chat.id, run.id)).length, 2)
console.log('Mock frontend workflow passed: project → chat → analysis → brief versions')
