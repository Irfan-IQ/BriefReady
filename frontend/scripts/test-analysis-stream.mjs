import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync('src/lib/analysisStream.ts', 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { readAnalysisStream } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)

function streamed(chunks) {
  return new Response(new ReadableStream({ start(controller) {
    for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk))
    controller.close()
  } }))
}

const stages = []
const result = await readAnalysisStream(streamed([
  'event: analysis_started\ndata: {}\n\nevent: extraction_com',
  'pleted\ndata: {"provisional":true}\n\nevent: verification_completed\ndata: {}\n\n',
  'event: result\ndata: {"analysis_id":"run-1"}\n\nevent: done\ndata: {}\n\n',
]), (stage) => stages.push(stage))
assert.deepEqual(stages, ['Reading request', 'Checking extracted requirements', 'Reconciling findings'])
assert.equal(result.analysis_id, 'run-1')
assert.ok(!stages.includes('Verified scope'))
await assert.rejects(readAnalysisStream(streamed(['event: error\ndata: {"message":"Gemini timed out"}\n\n'])), /Gemini timed out/)
await assert.rejects(readAnalysisStream(streamed(['event: done\ndata: {}\n\n'])), /without a result/)
console.log('Analysis stream parser passed')
