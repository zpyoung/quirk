import assert from 'node:assert/strict'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import type { Actions, Snapshot, Step } from '../src/types'
import { StepArea } from '../src/views/step-area'
import { createHash } from 'node:crypto'
import { createServer as httpServer } from 'node:http'
import { access } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { deflateSync } from 'node:zlib'
import { createServer } from 'vite'
import { chromium } from 'playwright-core'
import { StorybookPanel } from '../src/views/storybook'
import * as model from '../src/views/storybook-model'

const actions: Actions = { submit: async () => 'ok', send: async () => 'ok', saveDraft: async () => 'ok' }
const step = { v: 1, id: 'review', nonce: 'nonce', stage: 'ux-review', kind: 'storybook-review', title: 'Project review', revision: 'r1' } as const
const snapshot: Snapshot = { rev: 1, mode: 'app', step, step_state: 'open', status: null, stages: [], decisions: [], chat: [], threads: [], review_registered: false }
const html = renderToStaticMarkup(createElement(StepArea, { snapshot, token: 'private-token', actions }))
assert.match(html, /data-step-kind="storybook-review"/, 'registered Storybook step must render its own view')
assert.match(html, /Preparing review/, 'report loading must be explicit, not a blank product surface')
assert.match(html, /Skip review/, 'Skip must remain available while resources are unavailable')

const variants = model.DEFAULT_VARIANTS
const inventory = [{ id: 'editor', screen: 'Document editor', state: 'Saved', storyId: 'editor--saved', ready: '[data-state="saved"]', proposed: ['Save status'], variants: [{ id: 'night', width: 800, height: 600, theme: 'night', args: 'label:Save changes;disabled:false', globals: 'theme:night', themeReady: '.theme-night' }] }]
const digest = 'a'.repeat(64)
const makeReport = (): model.StoryReport => ({ v: 1, revision: 'r1', mode: 'review', origin: 'http://127.0.0.1:6111', environment: 'Chrome 130 · macOS · en-US · UTC · scale 1 · reduced motion', inventory: structuredClone(inventory), views: structuredClone(model.caseVariants(inventory[0])).map((variant) => ({ id: inventory[0].id, screen: inventory[0].screen, state: inventory[0].state, storyId: inventory[0].storyId, ready: inventory[0].ready, proposed: inventory[0].proposed, variant, storyPath: model.storyPath(inventory[0], variant), status: 'ready', expected: digest })) })
const parse = (raw: unknown) => model.parseReport(raw, 'r1', 'http://127.0.0.1:6112')
const report = parse(makeReport())
assert.equal(report.inventory[0].variants?.length, 1, 'inventory is not rewritten with implicit defaults')
for (const change of [
  (r: model.StoryReport) => { r.views.pop() },
  (r: model.StoryReport) => { r.views.push(r.views[0]) },
  (r: model.StoryReport) => { r.views[0].variant.width = 390 },
  (r: model.StoryReport) => { r.views[0].state = 'Unsaved' },
  (r: model.StoryReport) => { r.views[0].expected = '../../private.png' },
  (r: model.StoryReport) => { r.views[0].storyPath += '&t=secret' },
  (r: model.StoryReport) => { r.views[0].storyPath = '//127.0.0.1:6112/iframe.html?id=editor--saved&viewMode=story' },
  (r: model.StoryReport) => { r.inventory[0].variants![0].globals = undefined },
  (r: model.StoryReport) => { r.origin = 'http://user:password@127.0.0.1:6111' },
  (r: model.StoryReport) => { r.origin = 'http://127.0.0.1:6112' },
  (r: model.StoryReport) => { r.revision = 'old' },
  (r: model.StoryReport) => { r.views[0].status = 'match' },
]) { const bad = makeReport(); change(bad); assert.throws(() => parse(bad), 'invalid or altered protocol evidence must fail closed') }
const port80 = makeReport(); port80.origin = 'http://127.0.0.1:80'
assert.equal(parse(port80).origin, port80.origin, 'explicit numeric port 80 is a valid loopback origin')
assert.equal(model.reviewDuringRun('?view=diff&task=T1', step, 'open', null), false, 'explicit diff must not be replaced by review')
assert.equal(model.reviewDuringRun('?view=findings&round=R1', step, 'open', null), false)
assert.equal(model.reviewDuringRun('', step, 'open', null), true)
assert.equal(model.reviewDuringRun('', step, 'open', step.id), false)
const seen = new Set(report.views.map(model.pairKey))
assert.equal(model.verdictAllowed(report, 'looks-right', new Set(), []), false)
assert.equal(model.verdictAllowed(report, 'looks-right', seen, []), true)
const pin = model.pinBlock('r1', report.views[1], 0, 1000)
assert.equal(pin, 'story:r1/editor/mobile/x0-y1000')
assert.deepEqual(model.parsePin(pin), { revision: 'r1', id: 'editor', variant: 'mobile', x: 0, y: 1000 })
assert.equal(model.parsePin(pin.replace('1000', '1001')), null)
const thread: import('../src/types').Thread = { id: 't1', step: step.id, block_id: pin, messages: [{ from: 'user', text: 'Review note', timestamp: '' }] }
assert.equal(model.verdictAllowed(report, 'looks-right', seen, [thread]), false)
thread.messages.push({ from: 'agent', text: 'Addressed', timestamp: '' })
assert.equal(model.verdictAllowed(report, 'looks-right', seen, [thread]), true)
thread.messages.push({ from: 'user', text: 'Follow-up', timestamp: '' })
assert.equal(model.verdictAllowed(report, 'looks-right', seen, [thread]), false, 'an old reply cannot close a later user message')
assert.equal(model.verdictAllowed(report, 'looks-right', seen, [], new Set(['editor/mobile:expected'])), false)
for (const verdict of ['needs-changes', 'skip', 'offline', 'retry'] as const) assert.equal(model.verdictAllowed(report, verdict, new Set(), [thread]), true)
const failed = makeReport(); failed.views[0] = { ...failed.views[0], status: 'unverified', error: 'Project font missing' }
assert.equal(parse(failed).views[0].expected, digest, 'a last-good image stays available without becoming a ready capture')
assert.equal(model.verdictAllowed(failed, 'looks-right', seen, []), false)
const comparison = makeReport(); comparison.mode = 'compare'; comparison.views = comparison.views.map((v) => ({ ...v, status: 'match', actual: v.expected, changedPixels: 0 }))
parse(comparison)
const reencodedMatch = structuredClone(comparison); reencodedMatch.views[0].actual = 'd'.repeat(64)
assert.equal(parse(reencodedMatch).views[0].status, 'match', 'decoded pixels, not PNG encoding bytes, determine a match')
const missingBaseline = structuredClone(comparison); missingBaseline.views[0] = { ...missingBaseline.views[0], status: 'unverified', expected: undefined, actual: undefined, changedPixels: undefined, error: 'App unavailable' }
assert.throws(() => parse(missingBaseline), 'a failed app capture must retain the approved target')
assert.equal(model.verdictAllowed(comparison, 'continue', new Set(), []), true)
for (const verdict of ['looks-right', 'needs-changes', 'restore', 'revise', 'offline', 'skip'] as const) assert.equal(model.verdictAllowed(comparison, verdict, seen, []), false)
comparison.views[1] = { ...comparison.views[1], status: 'changed', actual: 'b'.repeat(64), diff: 'c'.repeat(64), changedPixels: 1 }
parse(comparison)
assert.equal(model.verdictAllowed(comparison, 'continue', seen, []), false)
assert.equal(model.verdictAllowed(comparison, 'restore', seen, []), true)
assert.equal(model.verdictAllowed(comparison, 'revise', seen, []), true)
comparison.views[2] = { ...comparison.views[2], status: 'unverified', actual: undefined, changedPixels: undefined, error: 'App unavailable' }
parse(comparison)
assert.equal(model.verdictAllowed(comparison, 'continue', seen, []), false)
const comparisonHTML = renderToStaticMarkup(createElement(StorybookPanel, { step: step as Extract<Step, { kind: 'storybook-review' }>, actions, token: 'private-token', changed: new Set<string>(), draft: null, report: comparison }))
assert.match(comparisonHTML, /Restore approved look/)
assert.match(comparisonHTML, /Review new look/)
assert.match(comparisonHTML, /1 matched · 1 changed · 1 unverified/)
assert.doesNotMatch(comparisonHTML, /Looks right/)
assert.deepEqual(model.fitViewport(1440, 900, 360), { scale: .25, width: 360, height: 225 })
assert.equal(variants[1].width, 390)

// A selected frame is the only authority, never iframe load or a matching message from elsewhere.
let now = 0
let tick = () => {}
let listener: ((e: MessageEvent) => void) | null = null
let released = 0
const host = { addEventListener(_type: string, fn: EventListener) { listener = fn as (e: MessageEvent) => void }, removeEventListener(_type: string, fn: EventListener) { assert.equal(fn, listener); listener = null; released++ } }
const source = {} as Window
const states: string[] = []
const release = model.watchPreview(host as unknown as Window, source, report.origin, report.views[0].storyPath, (state) => states.push(state), { now: () => now, every(fn) { tick = fn; return 1 as unknown as ReturnType<typeof setInterval> }, clear() { released++; tick = () => {} } })
const message = (patch: Record<string, unknown> = {}) => listener?.({ source, origin: report.origin, data: { type: 'quirk-story-ready', path: report.views[0].storyPath }, ...patch } as MessageEvent)
message({ source: {} }); message({ origin: 'http://127.0.0.1:9' }); message({ data: { type: 'quirk-story-ready', path: report.views[1].storyPath + '&wrong=1' } })
assert.deepEqual(states, ['loading'])
message(); assert.deepEqual(states, ['loading', 'ready'])
now = 5999; tick(); assert.equal(states.at(-1), 'ready')
now = 6000; tick(); assert.equal(states.at(-1), 'error')
message(); assert.equal(states.at(-1), 'ready', 'a valid heartbeat can recover the selected preview')
release(); assert.equal(released, 2); assert.equal(listener, null)

const submitted: unknown[] = []
let resolveSubmit!: (value: 'ok' | 'error' | 'superseded') => void
const transport = model.createReviewTransport({ submit(payload) { submitted.push(payload); return new Promise((resolve) => { resolveSubmit = resolve }) }, send: async () => 'ok' })
const pending = transport.post('submit', { verdict: 'retry' })
assert.equal(await transport.post('submit', { verdict: 'skip' }), 'error')
assert.equal(await transport.post('comment', { block_id: pin, text: 'Note' }), 'error')
resolveSubmit('error'); assert.equal(await pending, 'error'); assert.equal(transport.locked, false)
const retry = transport.post('submit', { verdict: 'retry' }); resolveSubmit('ok'); await retry
assert.equal(transport.locked, true); assert.equal(await transport.post('submit', { verdict: 'skip' }), 'error')
assert.equal(submitted.length, 2)

// PNG protocol fixtures have real viewport dimensions. They are test evidence, not product UI.
function png(width: number, height: number, shade = 240): Buffer {
  const crc = (data: Buffer) => { let value = 0xffffffff; for (const byte of data) { value ^= byte; for (let bit = 0; bit < 8; bit++) value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0) } return (value ^ 0xffffffff) >>> 0 }
  const chunk = (name: string, data: Buffer) => { const nameBytes = Buffer.from(name); const head = Buffer.alloc(4); head.writeUInt32BE(data.length); const tail = Buffer.alloc(4); tail.writeUInt32BE(crc(Buffer.concat([nameBytes, data]))); return Buffer.concat([head, nameBytes, data, tail]) }
  const header = Buffer.alloc(13); header.writeUInt32BE(width); header.writeUInt32BE(height, 4); header[8] = 8; header[9] = 6
  const pixels = Buffer.alloc((width * 4 + 1) * height, shade)
  for (let y = 0; y < height; y++) pixels[y * (width * 4 + 1)] = 0
  return Buffer.concat([Buffer.from('89504e470d0a1a0a', 'hex'), chunk('IHDR', header), chunk('IDAT', deflateSync(pixels)), chunk('IEND', Buffer.alloc(0))])
}
let executablePath: string | undefined
for (const path of [process.env.CHROME_PATH, chromium.executablePath(), '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium']) {
  if (!path) continue
  try { await access(path); executablePath = path; break } catch { /* Try another installed browser; never install implicitly. */ }
}
assert.ok(executablePath, 'Real Chrome is required for the focused view check; unavailable is not a pass')
const appRoot = fileURLToPath(new URL('../', import.meta.url))
const vite = await createServer({ configFile: false, root: appRoot, logLevel: 'error', server: { host: '127.0.0.1', port: 0 }, plugins: [{
  name: 'storybook-behavior-check',
  resolveId(id) { if (id === 'virtual:storybook-check') return '\0storybook-check' },
  load(id) { if (id !== '\0storybook-check') return; return `
    import React from 'react'; import { createRoot } from 'react-dom/client'; import { flushSync } from 'react-dom';
    import { StepArea } from '/src/views/step-area.tsx'; import '/src/views/storybook.css';
    const root = createRoot(document.getElementById('root')); let version = 0; let threads = [];
    window.events = []; window.result = 'ok';
    const actions = {submit: async p => { window.events.push({type:'submit',...p}); return window.result }, send: async (type,p) => { window.events.push({type,...p}); return window.result }, saveDraft: async () => 'ok'};
    window.mount = (nextThreads, fresh = true) => { if(nextThreads) threads=nextThreads; if(fresh) version++;
      flushSync(() => root.render(React.createElement(StepArea, {key:version, snapshot:${JSON.stringify(snapshot).replace('"threads":[]', '"threads":threads')}, token:'private-token', actions}))); };
    window.mount();
  ` },
  configureServer(server) { server.middlewares.use('/__storybook-check', async (_req, res) => { res.setHeader('Content-Type', 'text/html'); res.end(await server.transformIndexHtml('/__storybook-check', '<html><head><meta name="viewport" content="width=device-width, initial-scale=1"></head><body><div id="root"></div><script type="module" src="/@id/virtual:storybook-check"></script></body></html>')) }) },
}] })
let companionOrigin = ''
let heartbeat = true
const preview = httpServer()
// The probe can disconnect independently of the loaded product document.
preview.on('request', (req, res) => {
  res.setHeader('Cache-Control', 'no-store')
  if (req.url === '/probe') { res.statusCode = heartbeat ? 200 : 503; res.end(); return }
  res.setHeader('Content-Type', 'text/html'); res.end(`<html><body><p data-state="saved">Named test marker</p><script>setInterval(() => fetch('/probe', {cache:'no-store'}).then(r => { if(r.ok) parent.postMessage({type:'quirk-story-ready',path:location.pathname+location.search}, ${JSON.stringify(companionOrigin)}) }), 1000)</script></body></html>`)
})
const browser = await chromium.launch({ executablePath, headless: true })
try {
  await vite.listen()
  companionOrigin = vite.resolvedUrls!.local[0].replace(/\/$/, '')
  await new Promise<void>((resolve) => preview.listen(0, '127.0.0.1', resolve))
  const previewPort = (preview.address() as { port: number }).port
  let servedReport = makeReport(); servedReport.origin = `http://127.0.0.1:${previewPort}`
  const images = new Map<string, Buffer>()
  for (const row of servedReport.views) { const bytes = png(row.variant.width, row.variant.height); const hash = createHash('sha256').update(bytes).digest('hex'); row.expected = hash; images.set(hash, bytes) }
  let reportError = false
  let missingImage = ''
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const browserErrors: string[] = []
  page.on('pageerror', (error) => { browserErrors.push(error.message); console.error('Browser runtime error:', error.message) })
  page.on('console', (message) => { if (message.type() === 'error' && !message.text().startsWith('Failed to load resource:')) browserErrors.push(message.text()) })
  await page.route('**/_quirk/storybook/**', async (route) => {
    const url = new URL(route.request().url())
    assert.equal(url.searchParams.get('t'), 'private-token')
    const headers = { 'Cache-Control': 'no-store' } // The companion's _reply applies this to reports and images, including failures.
    if (url.pathname.endsWith('/report.json')) { await route.fulfill({ status: reportError ? 503 : 200, headers, contentType: 'application/json', body: JSON.stringify(servedReport) }); return }
    const hash = /\/images\/([a-f0-9]{64})\.png$/.exec(url.pathname)?.[1]
    await route.fulfill({ status: hash && images.has(hash) && hash !== missingImage ? 200 : 404, headers, contentType: 'image/png', body: hash && hash !== missingImage && images.get(hash) || Buffer.alloc(0) })
  })
  await page.goto(`${companionOrigin}/__storybook-check`)
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.getByText('Live example ready · interactions use sample data', { exact: true }).waitFor()
  assert.equal(await button('Looks right').isDisabled(), true, 'live interaction does not inspect hidden captures')
  const manager = page.getByRole('link', { name: 'Open in local Storybook' })
  assert.equal(await manager.getAttribute('href'), `${servedReport.origin}/?path=/story/editor--saved`)
  await page.getByLabel('View', { exact: true }).selectOption('night')
  const opened = context.waitForEvent('page')
  await manager.click()
  const storybook = await opened
  await storybook.waitForLoadState()
  const target = new URL(storybook.url())
  assert.equal(target.origin, servedReport.origin)
  assert.equal(target.pathname, '/')
  assert.equal(target.hash, '')
  assert.deepEqual([...target.searchParams], [
    ['path', '/story/editor--saved'], ['args', 'label:Save changes;disabled:false'], ['globals', 'theme:night'],
  ])
  assert.deepEqual(await storybook.evaluate(() => [window.opener, document.referrer]), [null, ''])
  await storybook.close()
  assert.equal(await button('Looks right').isDisabled(), true, 'opening Storybook is not approval')
  await page.getByLabel('View', { exact: true }).selectOption('desktop')
  await page.getByText('Live example ready · interactions use sample data', { exact: true }).waitFor()
  const frame = page.locator('iframe')
  assert.equal(await frame.getAttribute('sandbox'), 'allow-scripts allow-same-origin')
  assert.equal(await frame.getAttribute('referrerpolicy'), 'no-referrer')
  assert.ok(!(await frame.getAttribute('src'))!.includes('private-token'))
  const actualSize = await frame.evaluate((el) => ({ width: el.getBoundingClientRect().width, height: el.getBoundingClientRect().height, viewport: (el as HTMLIFrameElement).width }))
  assert.equal(actualSize.viewport, '1440'); assert.ok(actualSize.width <= 390); assert.ok(Math.abs(actualSize.width / actualSize.height - 1440 / 900) < .001)
  await page.evaluate(() => { (window as any).previousFrame = document.querySelector('iframe') })
  await page.getByLabel('View', { exact: true }).selectOption('mobile')
  await page.getByText('Live example ready · interactions use sample data', { exact: true }).waitFor()
  assert.equal(await frame.getAttribute('width'), '390')
  assert.equal(await page.evaluate(() => document.querySelector('iframe') !== (window as any).previousFrame), true, 'size changes mount a fresh frame')
  heartbeat = false
  await page.getByText('Preview disconnected or timed out.', { exact: false }).waitFor()
  await button('Retry live preview').click(); heartbeat = true
  await page.getByText('Live example ready · interactions use sample data', { exact: true }).waitFor()
  await button('Approval images').click()
  assert.equal(await page.locator('iframe').count(), 0, 'leaving live view releases its frame')
  for (const row of servedReport.views) await page.getByLabel('View', { exact: true }).selectOption(row.variant.id)
  await page.waitForFunction(() => !(Array.from(document.querySelectorAll('button')).find(b => b.textContent === 'Looks right') as HTMLButtonElement)?.disabled)
  await page.getByLabel('View', { exact: true }).selectOption('mobile')
  await button('Comment on frozen image').click()
  await page.getByLabel('X (0–1000)', { exact: true }).focus()
  await page.keyboard.press('Home')
  for (let i = 0; i < 250; i++) await page.keyboard.press('ArrowRight')
  await page.getByLabel('Y (0–1000)', { exact: true }).focus()
  await page.keyboard.press('End')
  for (let i = 0; i < 250; i++) await page.keyboard.press('ArrowLeft')
  await page.getByLabel('Note', { exact: true }).fill('Keep this target')
  await page.evaluate(() => { (window as any).result = 'error' })
  await button('Post note').click()
  await page.getByText('Comment was not accepted.', { exact: false }).waitFor()
  assert.equal(await page.getByLabel('Note', { exact: true }).inputValue(), 'Keep this target')
  await page.getByLabel('View', { exact: true }).selectOption('desktop')
  assert.equal(await page.getByLabel('Note', { exact: true }).inputValue(), '')
  await page.getByLabel('View', { exact: true }).selectOption('mobile')
  assert.equal(await page.getByLabel('Note', { exact: true }).inputValue(), 'Keep this target', 'switching views retains feedback on its original tuple')
  await page.evaluate(() => { (window as any).result = 'ok' })
  await button('Post note').click()
  const posted = await page.evaluate(() => (window as any).events.at(-1))
  assert.deepEqual(posted, { type: 'comment', block_id: 'story:r1/editor/mobile/x250-y750', text: 'Keep this target' })
  const liveThread = { ...thread, block_id: posted.block_id, messages: [{ from: 'user', text: posted.text, timestamp: '' }] }
  await page.evaluate((t) => (window as any).mount([t], false), liveThread)
  assert.equal(await button('Looks right').isDisabled(), true)
  liveThread.messages.push({ from: 'agent', text: 'Addressed', timestamp: '' })
  await page.evaluate((t) => (window as any).mount([t], false), liveThread)
  await page.waitForFunction(() => !(Array.from(document.querySelectorAll('button')).find(b => b.textContent === 'Looks right') as HTMLButtonElement)?.disabled)
  await page.getByLabel('Review feedback (optional)', { exact: true }).fill('Final feedback')
  await page.evaluate(() => { (window as any).result = 'error' })
  await button('Looks right').click()
  await page.getByText('The action was rejected', { exact: false }).waitFor()
  assert.equal(await page.getByLabel('Review feedback (optional)', { exact: true }).inputValue(), 'Final feedback')
  assert.equal(await button('Skip review').isEnabled(), true)
  await page.evaluate(() => { (window as any).result = 'ok' })
  await button('Skip review').click()
  assert.equal(await button('Looks right').isDisabled(), true)
  assert.equal(await button('Retry captures').isDisabled(), true)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), '390px companion must not horizontally overflow')

  // Actual compare panel and immutable last-good recovery, not mocked component output.
  servedReport = { ...servedReport, mode: 'compare', views: servedReport.views.map((v, i) => ({ ...v, actual: v.expected, status: i === 1 ? 'changed' : 'match', changedPixels: i === 1 ? 1 : 0, ...(i === 1 ? { diff: v.expected } : {}) })) }
  await page.evaluate(() => (window as any).mount([], true))
  await page.getByRole('heading', { name: 'App comparison', exact: true }).waitFor()
  assert.equal(await manager.count(), 0, 'app comparison does not require a running Storybook')
  assert.equal(await button('Continue').isDisabled(), true)
  await page.getByLabel('View', { exact: true }).selectOption('mobile')
  await page.getByAltText('Difference highlight').waitFor()
  await page.getByLabel('Highlight differences').uncheck()
  assert.equal(await page.getByAltText('Difference highlight').count(), 0)
  await button('Restore approved look').click()
  assert.equal((await page.evaluate(() => (window as any).events.at(-1))).verdict, 'restore')
  servedReport.views = servedReport.views.map((v) => ({ ...v, status: 'match', changedPixels: 0, diff: undefined }))
  await page.evaluate(() => (window as any).mount([], true))
  await page.getByText('Exact match · zero changed pixels').waitFor()
  await button('Continue').click()
  assert.equal((await page.evaluate(() => (window as any).events.at(-1))).verdict, 'continue')
  // A fresh digest prevents Chrome's decoded-image cache from satisfying a remount with old evidence.
  const baseline = servedReport.views[0].expected!
  const unavailable = png(servedReport.views[0].variant.width, servedReport.views[0].variant.height, 239)
  missingImage = createHash('sha256').update(unavailable).digest('hex')
  assert.equal(images.has(missingImage), false, 'the unavailable image URL has never been loaded')
  images.set(missingImage, unavailable)
  servedReport.views[0] = { ...servedReport.views[0], expected: missingImage, actual: missingImage }
  const missingResponse = page.waitForResponse((response) => response.url().includes(`/images/${missingImage}.png`) && response.status() === 404)
  await page.evaluate(() => (window as any).mount([], true))
  await missingResponse
  await page.getByText('Image unavailable or wrong size.', { exact: false }).first().waitFor()
  assert.equal(await button('Continue').isDisabled(), true, 'missing frozen evidence blocks completion even on a matching report')
  missingImage = ''
  servedReport.views[0].expected = baseline
  servedReport.mode = 'review'; servedReport.views = servedReport.views.map((v) => ({ ...v, status: 'unverified', actual: undefined, changedPixels: undefined, error: 'Fonts did not settle' }))
  await page.evaluate(() => (window as any).mount([], true))
  await page.getByText('Fonts did not settle', { exact: true }).waitFor()
  assert.equal(await button('Looks right').isDisabled(), true)
  await button('Comment on frozen image').click()
  assert.equal(await button('Post note').isDisabled(), true, 'prior images are read-only')
  assert.equal(await button('Skip review').isEnabled(), true)
  reportError = true
  await page.evaluate(() => (window as any).mount([], true))
  await page.getByText('Review evidence unavailable', { exact: true }).waitFor()
  assert.equal(await manager.count(), 0, 'never link to the previous revision on a report error')
  await button('Use offline review').click()
  assert.equal((await page.evaluate(() => (window as any).events.at(-1))).verdict, 'offline')
  assert.deepEqual(browserErrors, [], 'the real view must render without runtime errors')
  await context.close()
} finally { await browser.close(); await vite.close(); await new Promise<void>((resolve) => preview.close(() => resolve())) }
console.log('storybook-check passed: protocol coverage, verdicts, immutable pins, heartbeat expiry/cleanup, and real responsive view actions in Chrome.')
