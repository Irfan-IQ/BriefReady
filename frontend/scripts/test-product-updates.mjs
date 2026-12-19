import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync('src/lib/productUpdates.ts', 'utf8')
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
const { activeRelease, productUpdates, releaseStorageKey, readReleaseProgress, writeReleaseProgress, featureDestination } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString('base64')}`)
const stored = new Map()
globalThis.localStorage = { getItem: (key) => stored.get(key) ?? null, setItem: (key, value) => stored.set(key, value) }
const key = releaseStorageKey('user:one', activeRelease.id)
const other = releaseStorageKey('user:two', activeRelease.id)
const future = releaseStorageKey('user:one', 'next-release')
assert.equal(productUpdates.filter((item) => item.id === activeRelease.id).length, 1)
assert.equal(activeRelease.features.length, 3)
assert.deepEqual(readReleaseProgress(key, 3), { acknowledged: false, step: 0 })
writeReleaseProgress(key, { acknowledged: false, step: 1 })
assert.deepEqual(readReleaseProgress(key, 3), { acknowledged: false, step: 1 }, 'unfinished step survives refresh')
writeReleaseProgress(key, { acknowledged: true, step: 1 })
assert.equal(readReleaseProgress(key, 3).acknowledged, true, 'early dismissal is retained')
assert.equal(readReleaseProgress(other, 3).acknowledged, false, 'separate accounts')
assert.equal(readReleaseProgress(future, 3).acknowledged, false, 'future release is independent')
assert.equal(readReleaseProgress(releaseStorageKey('guest', activeRelease.id), 3).acknowledged, false)
stored.set(other, '{broken json')
assert.deepEqual(readReleaseProgress(other, 3), { acknowledged: false, step: 0 })
stored.set(other, JSON.stringify({ acknowledged: 'true', step: 99 }))
assert.deepEqual(readReleaseProgress(other, 3), { acknowledged: false, step: 2 })
stored.set(other, JSON.stringify({ step: -8 }))
assert.equal(readReleaseProgress(other, 3).step, 0)
stored.set(other, 'null')
assert.deepEqual(readReleaseProgress(other, 3), { acknowledged: false, step: 0 })
globalThis.localStorage = { getItem() { throw Error('blocked') }, setItem() { throw Error('blocked') } }
writeReleaseProgress(key, { acknowledged: true, step: 2 })
assert.deepEqual(readReleaseProgress(key, 3), { acknowledged: true, step: 2 }, 'storage failure retains session acknowledgement')
const [inputs, forms, versions] = activeRelease.features
assert.equal(featureDestination(inputs, '/').route, '/app/new')
assert.equal(featureDestination(forms, '/').route, '/app/projects')
assert.equal(featureDestination(versions, '/app/p/real-project/c/chat').route, '/app/p/real-project/versions')
assert.equal(featureDestination(versions, '/app/chats').route, '/app/projects')
assert.equal(featureDestination(forms, '/app/p/real-project/c/real-chat/r/real-run').route, '/app/p/real-project/c/real-chat/r/real-run#suggested-questions')
assert.equal(featureDestination(forms, '/app/c/standalone/r/run').route, '/app/projects')
assert.equal(featureDestination(forms, '/app/p/real-project/c/chat').route, '/app/p/real-project')
console.log('Product updates: release isolation, guest/account persistence, resume, acknowledgement, storage failures and real feature destinations passed.')
