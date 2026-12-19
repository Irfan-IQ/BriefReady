// Uses an isolated, already-running headless Chromium/Edge CDP session. No browser dependency needed.
import assert from 'node:assert/strict'
import { writeFileSync } from 'node:fs'

const origin = process.argv[2] ?? 'http://localhost:5173'
const debuggerOrigin = process.argv[3] ?? 'http://127.0.0.1:9333'
const target = await (await fetch(`${debuggerOrigin}/json/new?${encodeURIComponent(origin)}`, { method: 'PUT' })).json()
const socket = new WebSocket(target.webSocketDebuggerUrl)
await new Promise((resolve) => socket.addEventListener('open', resolve, { once: true }))
let sequence = 0
const pending = new Map()
const exceptions = []
let user = null
let failAcknowledgement = false
const seen = new Map()
function send(method, params = {}) {
  const id = ++sequence
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject })
    socket.send(JSON.stringify({ id, method, params }))
  })
}
socket.addEventListener('message', async (event) => {
  const message = JSON.parse(event.data)
  if (message.id) {
    const request = pending.get(message.id)
    pending.delete(message.id)
    if (message.error) request?.reject(Error(JSON.stringify(message.error)))
    else request?.resolve(message.result)
  }
  if (message.method === 'Runtime.exceptionThrown') exceptions.push(message.params.exceptionDetails)
  if (message.method !== 'Fetch.requestPaused') return
  const { requestId, request } = message.params
  const url = new URL(request.url)
  let body
  let responseCode = 200
  if (request.method === 'OPTIONS') {
    await send('Fetch.fulfillRequest', { requestId, responseCode: 204, responseHeaders: [{ name: 'Access-Control-Allow-Origin', value: origin }, { name: 'Access-Control-Allow-Credentials', value: 'true' }, { name: 'Access-Control-Allow-Headers', value: 'content-type' }, { name: 'Access-Control-Allow-Methods', value: 'GET, POST, OPTIONS' }] })
    return
  }
  if (url.pathname === '/auth/me') {
    body = user ? { user: { ...user, last_seen_release: seen.get(user.id) ?? null } } : {}
    responseCode = user ? 200 : 401
  } else if (url.pathname === '/auth/release-acknowledgement') {
    responseCode = failAcknowledgement ? 503 : 204
    if (!failAcknowledgement && user) seen.set(user.id, JSON.parse(request.postData).release_id)
  } else if (url.pathname === '/api/v1/projects' || url.pathname === '/api/v1/chats') body = []
  else { await send('Fetch.continueRequest', { requestId }); return }
  await send('Fetch.fulfillRequest', { requestId, responseCode, responseHeaders: [{ name: 'Content-Type', value: 'application/json' }, { name: 'Access-Control-Allow-Origin', value: origin }, { name: 'Access-Control-Allow-Credentials', value: 'true' }], body: Buffer.from(body === undefined ? '' : JSON.stringify(body)).toString('base64') })
})
async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails))
  return result.result.value
}
async function waitFor(expression) {
  for (let tries = 0; tries < 150; tries++) {
    if (await evaluate(`Boolean(${expression})`)) return
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  throw Error(`Timed out: ${expression}`)
}
const dialog = "document.querySelector('.updates-modal')"
const title = "document.querySelector('.updates-feature-copy h3')?.textContent"
async function click(selector) { await evaluate(`(() => { const button = document.querySelector(${JSON.stringify(selector)}); button.focus(); button.click() })()`) }
async function reload() { await send('Page.reload'); await waitFor("document.querySelector('.updates-entry:not(:disabled)') && !document.getElementById('intro-root')") }
async function key(key, shift = false) { await send('Input.dispatchKeyEvent', { type: 'keyDown', key, modifiers: shift ? 8 : 0 }); await send('Input.dispatchKeyEvent', { type: 'keyUp', key }) }

try {
  await send('Runtime.enable')
  await send('Page.enable')
  await send('Fetch.enable', { patterns: [{ urlPattern: '*/auth/*' }, { urlPattern: '*/api/v1/projects' }, { urlPattern: '*/api/v1/chats' }] })
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] })
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false })
  await send('Page.navigate', { url: origin })
  await waitFor("document.querySelector('.updates-entry:not(:disabled)')")
  await evaluate("Object.keys(localStorage).filter(key => key.startsWith('briefready:updates:')).forEach(key => localStorage.removeItem(key))")
  await reload()
  await waitFor(`${title} === 'One Brief, More Ways to Start'`)
  await click('.updates-primary')
  assert.equal(await evaluate(title), 'Collect Client Clarifications Easily')
  await click('.updates-secondary')
  assert.equal(await evaluate(title), 'One Brief, More Ways to Start')
  await click('.updates-progress button:nth-child(2)')
  await reload()
  await waitFor(`${title} === 'Collect Client Clarifications Easily'`)
  await click('.updates-progress button:nth-child(3)')
  assert.equal(await evaluate(title), 'Track Changes Across Brief Versions')
  await click('.updates-primary')
  await waitFor(`!${dialog}`)
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'completion prevents automatic reopen')
  await click('.updates-entry')
  assert.equal(await evaluate("document.querySelectorAll('.updates-cards article').length"), 3)
  if (process.argv[4]) {
    const screenshot = await send('Page.captureScreenshot', { format: 'png' })
    writeFileSync(process.argv[4].replace(/\.png$/, '-desktop.png'), Buffer.from(screenshot.data, 'base64'))
  }
  await click('.updates-overview .updates-primary')
  await evaluate("document.querySelector('.updates-controls .updates-primary').focus()")
  await key('Tab')
  assert.equal(await evaluate("document.activeElement.className"), 'br-modal-close', 'Tab wraps to close')
  await key('Tab', true)
  assert.equal(await evaluate("document.activeElement.className"), 'updates-primary', 'Shift+Tab wraps to last control')
  await key('Escape')
  assert.equal(await evaluate(`!!${dialog}`), false)

  await click('.updates-entry')
  await click('.updates-cards article:nth-child(2) .updates-explore')
  await waitFor("location.pathname === '/app/projects'")
  assert.ok(await evaluate("document.querySelector('.updates-hint').textContent.includes('Suggested Questions')"))
  await click('.updates-entry')
  await click('.updates-cards article:nth-child(3) .updates-explore')
  assert.equal(await evaluate("location.pathname"), '/app/projects')
  assert.ok(await evaluate("document.querySelector('.updates-hint').textContent.includes('Version History')"))
  assert.equal(await evaluate("document.activeElement.className"), 'updates-entry', 'focus restores to entry')

  await send('Emulation.setDeviceMetricsOverride', { width: 360, height: 640, deviceScaleFactor: 1, mobile: true })
  await click('.updates-entry')
  await click('.updates-overview .updates-primary')
  for (let index = 0; index < 3; index++) {
    await click(`.updates-progress button:nth-child(${index + 1})`)
    const bounds = await evaluate(`(() => { const modal = ${dialog}; const rect = modal.getBoundingClientRect(); const body = modal.querySelector('.br-modal-body'); return { left:rect.left, right:rect.right, bottom:rect.bottom, height:innerHeight, overflow:body.scrollWidth > body.clientWidth } })()`)
    assert.ok(bounds.left >= 0 && bounds.right <= 361 && bounds.bottom <= bounds.height, `mobile dialog bounds ${index}`)
    assert.equal(bounds.overflow, false, `no mobile horizontal overflow ${index}`)
  }
  if (process.argv[4]) {
    const screenshot = await send('Page.captureScreenshot', { format: 'png' })
    writeFileSync(process.argv[4], Buffer.from(screenshot.data, 'base64'))
  }
  await click('.br-modal-close')
  await click('[aria-label="Profile"]')
  await click('.br-profile button')
  assert.equal(await evaluate("!!document.querySelector('.updates-overview')"), true, 'profile can reopen updates')
  await click('.updates-overview .updates-primary')
  await click('.updates-explore')
  await waitFor("location.pathname === '/app/new'")
  assert.equal(await evaluate("!!document.querySelector('.updates-hint')"), true)
  assert.equal(await evaluate(`!!${dialog}`), false)

  // The app in real API mode reads these isolated session responses; no accounts or projects are created.
  user = { id: 'browser-test-one', email: 'one@example.com', display_name: 'Test One' }
  await reload()
  await waitFor(`${title} === 'One Brief, More Ways to Start'`)
  failAcknowledgement = true
  await click('.br-modal-close')
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'API failure keeps browser acknowledgement')
  failAcknowledgement = false
  await evaluate("window.dispatchEvent(new Event('online'))")
  for (let tries = 0; tries < 30 && !seen.has(user.id); tries++) await new Promise((resolve) => setTimeout(resolve, 100))
  assert.equal(seen.get(user.id), 'briefready-update-2026-12-v1', 'online retries acknowledgement')
  await evaluate("Object.keys(localStorage).filter(key => key.includes(encodeURIComponent('user:browser-test-one'))).forEach(key => localStorage.removeItem(key))")
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'server acknowledgement suppresses display without local storage')
  user = { id: 'browser-test-two', email: 'two@example.com', display_name: 'Test Two' }
  await reload()
  await waitFor(`${title} === 'One Brief, More Ways to Start'`)
  await click('.br-modal-close')
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'early close persists for second account')
  user = { id: 'browser-test-one', email: 'one@example.com', display_name: 'Test One' }
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'returning to first account preserves acknowledgement')
  user = null
  await reload()
  assert.equal(await evaluate(`!!${dialog}`), false, 'logout restores independent guest acknowledgement')
  assert.deepEqual(exceptions, [], 'no uncaught browser exceptions')
  console.log('Browser checks passed: auto-open, Next/Back/dots, resume, completion, refresh, manual/profile reopening, focus trap/restoration, Escape, 360px layout, input navigation, separate accounts, failed API acknowledgement and online retry.')
} finally {
  await send('Fetch.disable')
  const closed = new Promise((resolve) => socket.addEventListener('close', resolve, { once: true }))
  socket.close()
  await closed
  await fetch(`${debuggerOrigin}/json/close/${target.id}`)
}
