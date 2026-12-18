import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const storage = new Map()
globalThis.localStorage = {
  getItem: (key) => storage.get(key) ?? null,
  setItem: (key, value) => storage.set(key, value),
}

const fixture = JSON.parse(readFileSync('../shared/fixtures/analysis-full-pipeline.json', 'utf8').replace(/^\uFEFF/, ''))
const sampleRankings = JSON.parse(readFileSync('../shared/fixtures/clarifications-sample-presets.json', 'utf8'))
const sampleActionBrief = JSON.parse(readFileSync('../shared/fixtures/action-brief-sample.json', 'utf8'))
const sampleTechnologyRankings = JSON.parse(readFileSync('../shared/fixtures/technology-sample-presets.json', 'utf8'))
const presetSource = readFileSync('src/lib/clarificationPresets.ts', 'utf8')
const presetModule = ts.transpileModule(presetSource, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { clarificationPresets } = await import(`data:text/javascript;base64,${Buffer.from(presetModule).toString('base64')}`)
const technologyPresetSource = readFileSync('src/lib/technologyPresets.ts', 'utf8')
const technologyPresetModule = ts.transpileModule(technologyPresetSource, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { technologyPresets } = await import(`data:text/javascript;base64,${Buffer.from(technologyPresetModule).toString('base64')}`)
const titlesFile = readFileSync('src/lib/titles.ts', 'utf8')
const titlesSource = titlesFile.replaceAll('export ', '')
const titlesModule = ts.transpileModule(titlesFile, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { deriveChatTitle } = await import(`data:text/javascript;base64,${Buffer.from(titlesModule).toString('base64')}`)
const source = readFileSync('src/lib/mockApi.ts', 'utf8').replace(
  "import fixture from '../../../shared/fixtures/analysis-full-pipeline.json'",
  `const fixture = ${JSON.stringify(fixture)}`,
).replace(
  "import sampleRankings from '../../../shared/fixtures/clarifications-sample-presets.json'",
  `const sampleRankings = ${JSON.stringify(sampleRankings)}`,
).replace(
  "import { clarificationPresets } from './clarificationPresets'",
  `const clarificationPresets = ${JSON.stringify(clarificationPresets)}`,
).replace(
  "import sampleActionBrief from '../../../shared/fixtures/action-brief-sample.json'",
  `const sampleActionBrief = ${JSON.stringify(sampleActionBrief)}`,
).replace(
  "import sampleTechnologyRankings from '../../../shared/fixtures/technology-sample-presets.json'",
  `const sampleTechnologyRankings = ${JSON.stringify(sampleTechnologyRankings)}`,
).replace(
  "import { technologyPresets } from './technologyPresets'",
  `const technologyPresets = ${JSON.stringify(technologyPresets)}`,
).replace(
  "import { deriveChatTitle } from './titles'",
  titlesSource,
)
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const moduleUrl = `data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`
const { mockApi } = await import(moduleUrl)
assert.equal(deriveChatTitle('Need a landing page by Friday — colors TBD.'), 'Landing Page')
assert.equal(deriveChatTitle('Build a website with online ordering by March 15, 2027.'), 'Website with Online Ordering')
assert.equal(deriveChatTitle('Build a website; a landing page may be added later.'), 'Website')

const project = await mockApi.createProject({ name: 'Bakery' })
assert.equal((await mockApi.listProjects())[0].id, project.id)
const versionPage = await mockApi.listProjectVersions(project.id, 2)
assert.deepEqual(versionPage.items.map((item) => item.version_number), [4, 3])
assert.equal(versionPage.next_before_version, 3)
const olderVersions = await mockApi.listProjectVersions(project.id, 2, versionPage.next_before_version)
assert.deepEqual(olderVersions.items.map((item) => item.version_number), [2, 1])
assert.equal(olderVersions.next_before_version, null)
const version4 = await mockApi.getProjectVersion(project.id, versionPage.items[0].id)
assert.equal(version4.snapshot_format, 'project_requirement_ledger')
assert.equal(version4.snapshot.requirements.length, 5)
const version2 = await mockApi.getProjectVersion(project.id, olderVersions.items[0].id)
const version3 = await mockApi.getProjectVersion(project.id, versionPage.items[1].id)
const budgetPaymentComparison = await mockApi.compareProjectVersions(project.id, { base_version_id: version2.id, target_version_id: version3.id })
assert.equal(budgetPaymentComparison.summary.modified, 1)
assert.equal(budgetPaymentComparison.summary.clarified, 1)
assert.equal(budgetPaymentComparison.summary.unresolved_conflicts, 0)
assert.equal(budgetPaymentComparison.graph.edges.length, 4)
const conflictComparison = await mockApi.compareProjectVersions(project.id, { base_version_id: version3.id, target_version_id: version4.id })
assert.equal(conflictComparison.summary.added, 1)
assert.equal(conflictComparison.summary.unresolved_conflicts, 1)
assert.equal(conflictComparison.conflicts[0].classification, 'unresolved')
assert.ok(conflictComparison.graph.edges.some((edge) => edge.relationship === 'contradicts'))
await assert.rejects(() => mockApi.compareProjectVersions(project.id, { base_version_id: version3.id, target_version_id: version3.id }), /different versions/)
const reversed = await mockApi.compareProjectVersions(project.id, { base_version_id: version3.id, target_version_id: version2.id })
assert.equal(reversed.base_version_id, version3.id)
assert.equal(reversed.target_version_id, version2.id)
assert.equal((await mockApi.listProjectVersions(project.id)).items.length, 4)
assert.equal((await mockApi.getProjectContext(project.id)).shared_context, '')
await mockApi.saveProjectContext(project.id, 'Use the existing bakery brand palette.')
assert.equal((await mockApi.getProjectContext(project.id)).shared_context, 'Use the existing bakery brand palette.')
const chat = await mockApi.createChat(project.id, 'Request')
assert.equal((await mockApi.listChats(project.id))[0].id, chat.id)
const input = {
  text: fixture.input.text,
  source_id: 'client_request',
  project_type: 'software',
}
const run = await mockApi.createAnalysis(project.id, chat.id, input)
const inferred = (await mockApi.listProjects()).find((item) => item.id === project.id)
assert.equal(inferred.project_type, 'software')
assert.equal(inferred.deadline, '2027-03-15')
assert.equal(inferred.metadata_state.deadline.source, 'inferred')
await mockApi.updateProject(project.id, { deadline: null })
assert.equal((await mockApi.listProjects()).find((item) => item.id === project.id).metadata_state.deadline.locked, true)
await mockApi.quickAnalysis({ project_id: project.id, input, request_token: 'manual-clear' })
assert.equal((await mockApi.listProjects()).find((item) => item.id === project.id).deadline, null)
assert.equal(run.response.chat_title, fixture.chat_title)
assert.equal((await mockApi.getAnalysis(project.id, chat.id, run.id)).response.input.text, input.text)
assert.ok(run.response.requirements.some((item) => item.status === 'confirmed'))
const knowledge = await mockApi.getProjectKnowledge(project.id)
assert.ok(knowledge.confirmed_requirements.length > 0)
assert.equal(knowledge.shared_context, 'Use the existing bakery brand palette.')
assert.equal((await mockApi.listAnalyses(project.id, chat.id)).length, 1)
const initial = (await mockApi.listBriefVersions(project.id, chat.id, run.id))[0]
assert.equal(initial.version, 1)
const updated = await mockApi.saveBriefVersion(project.id, chat.id, run.id, `${initial.content}\nEdited.`, 1)
assert.equal(updated.version, 2)
assert.deepEqual((await mockApi.listBriefVersions(project.id, chat.id, run.id)).map((item) => item.version), [2, 1])
await assert.rejects(() => mockApi.saveBriefVersion(project.id, chat.id, run.id, 'Stale overwrite', 1), /newer version/)
assert.equal((await mockApi.listBriefVersions(project.id, chat.id, run.id)).length, 2)
const ranked = await mockApi.rerankClarifications(project.id, chat.id, run.id, clarificationPresets.balanced)
assert.deepEqual(new Set(ranked.ranked.map((item) => item.question_id)), new Set(run.response.questions.map((item) => item.id)))
const selected = ranked.ranked.slice(0, 2).map((item) => run.response.questions.find((question) => question.id === item.question_id))
const message = await mockApi.buildClarificationMessage(selected)
assert.ok(message.indexOf(selected[0].question) < message.indexOf(selected[1].question))
assert.match(message, /Suggested format:/)
const action = await mockApi.getActionBrief(project.id, chat.id, run.id)
assert.ok(action.dependency_levels.length > 0)
assert.deepEqual(action.blocked_tasks, sampleActionBrief.blocked_tasks)
const stacks = await mockApi.rerankTechnology(project.id, chat.id, run.id, technologyPresets.speed)
assert.equal(stacks.ranked_candidates.length, run.response.stack_candidates.length)
assert.ok(stacks.ranked_candidates.every((item, index, all) => index === 0 || (all[index - 1].score ?? 0) >= (item.score ?? 0)))
assert.equal((await mockApi.gmailStatus()).connected, false)
const quick = await mockApi.quickAnalysis({ input, request_token: 'title-check' })
assert.equal(quick.project_id, null)
assert.equal(quick.created_project, false)
assert.equal((await mockApi.listProjects()).length, 1)
assert.equal((await mockApi.listAllChats()).find((item) => item.id === quick.chat_id)?.title, fixture.chat_title)
assert.equal((await mockApi.getAnalysis('standalone', quick.chat_id, quick.run.id)).response.input.text, input.text)
await assert.rejects(() => mockApi.gmailConnect(), /backend API/)
console.log('Mock frontend workflow passed: project → chat → analysis → brief versions → clarifications → action plan → stack ranking')
