import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync('src/lib/projectVersionUtils.ts', 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { selectVersionPair, swapVersionPair, filterVersionGraph, supportsProjectSnapshot } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)

const versions = [{ id: 'v4', version_number: 4 }, { id: 'v3', version_number: 3 }, { id: 'v2', version_number: 2 }, { id: 'v1', version_number: 1 }]
assert.deepEqual(selectVersionPair(versions), { base: 'v3', target: 'v4' })
assert.deepEqual(selectVersionPair(versions, 'v1', 'v3'), { base: 'v1', target: 'v3' })
assert.deepEqual(selectVersionPair(versions, 'v2', 'v2'), { base: 'v3', target: 'v2' }, 'self-comparison falls back to two distinct versions')
assert.deepEqual(selectVersionPair(versions, 'missing', 'v3'), { base: 'v3', target: 'v4' })
assert.deepEqual(swapVersionPair('v1', 'v4'), { base: 'v4', target: 'v1' })
assert.equal(supportsProjectSnapshot('project_requirement_ledger', 1), true)
assert.equal(supportsProjectSnapshot('manual_snapshot', 1), false)
assert.equal(supportsProjectSnapshot('project_requirement_ledger', 2), false)

const graph = {
  nodes: [
    { id: 'b-budget', stable_requirement_id: 'budget', change_type: 'modified' },
    { id: 't-budget', stable_requirement_id: 'budget', change_type: 'modified' },
    { id: 'b-payment', stable_requirement_id: 'payment', change_type: 'common' },
    { id: 't-card', stable_requirement_id: 'card', change_type: 'added' },
  ],
  edges: [
    { id: 'e-budget', source: 'b-budget', target: 't-budget', relationship: 'modified' },
    { id: 'e-common', source: 'b-payment', target: 'b-payment', relationship: 'common' },
    { id: 'e-conflict', source: 'b-payment', target: 't-card', relationship: 'contradicts' },
  ],
}
const conflicts = [{ classification: 'unresolved', related_requirement_id: 'payment', target_requirement_id: 'card' }]
const changes = filterVersionGraph(graph, conflicts, 'changes')
assert.deepEqual(changes.edges.map((edge) => edge.id), ['e-budget', 'e-conflict'])
assert.deepEqual(new Set(changes.nodes.map((node) => node.id)), new Set(['b-budget', 't-budget', 'b-payment', 't-card']))
const contradictions = filterVersionGraph(graph, conflicts, 'contradictions')
assert.deepEqual(contradictions.edges.map((edge) => edge.id), ['e-conflict'])
assert.deepEqual(new Set(contradictions.nodes.map((node) => node.id)), new Set(['b-payment', 't-card']))
assert.equal(filterVersionGraph(graph, conflicts, 'all').nodes.length, 4)

const component = readFileSync('src/routes/VersionComparisonView.tsx', 'utf8')
const tracker = readFileSync('src/routes/ProjectVersions.tsx', 'utf8')
const css = readFileSync('src/routes/project-versions.css', 'utf8')
assert.match(component, /aria-label="Zoom in"/)
assert.match(component, /Accessible relationship list/)
assert.match(component, /View in graph/)
assert.match(component, /function GraphDetails/)
assert.match(component, /Previous wording/)
assert.match(component, /Current wording/)
assert.match(tracker, /if \(active\) setComparisonState/)
assert.match(tracker, /aria-controls="pv-version-panel"/)
assert.match(css, /@media \(max-width:520px\)/)
assert.match(css, /\.pv-graph-viewport[^\n]*overflow:auto/)
console.log('Version tracker helpers and UI contracts passed: selection, swapping, filters, unsupported formats, details, stale-response guards, and responsive graph')
