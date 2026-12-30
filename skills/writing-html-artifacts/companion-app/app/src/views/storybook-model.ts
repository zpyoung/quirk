import type { PostResult, Thread } from '../types'
import { pickPage } from '../run/format'

export interface Variant { id: string; width: number; height: number; theme: string; args?: string; globals?: string; themeReady?: string }
export interface StoryCase { id: string; screen: string; state: string; storyId: string; ready: string; proposed: string[]; variants?: Variant[] }
export interface StoryView extends Omit<StoryCase, 'variants'> {
  variant: Variant
  storyPath: string
  status: 'ready' | 'match' | 'changed' | 'unverified'
  error?: string
  expected?: string
  actual?: string
  diff?: string
  changedPixels?: number
}
export interface StoryReport { v: 1; revision: string; mode: 'review' | 'compare'; origin: string; environment: string; inventory: StoryCase[]; views: StoryView[] }
export type Verdict = 'looks-right' | 'needs-changes' | 'skip' | 'offline' | 'retry' | 'restore' | 'revise' | 'continue'
export const DEFAULT_VARIANTS: Variant[] = [
  { id: 'desktop', width: 1440, height: 900, theme: 'default' },
  { id: 'mobile', width: 390, height: 844, theme: 'default' },
]
const ID = /^[a-z0-9-]{1,40}$/
const HASH = /^[a-f0-9]{64}$/
const plain = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const text = (v: unknown): v is string => typeof v === 'string' && v.trim().length > 0 && v.length <= 16000
const id = (v: unknown): v is string => typeof v === 'string' && ID.test(v)
function requireThat(value: unknown, reason: string): asserts value { if (!value) throw new Error(reason) }
export const pairKey = (view: Pick<StoryView, 'id' | 'variant'>) => `${view.id}/${view.variant.id}`

function variant(value: unknown): asserts value is Variant {
  requireThat(plain(value) && id(value.id) && Number.isSafeInteger(value.width) && Number.isSafeInteger(value.height) && Number(value.width) > 0 && Number(value.height) > 0 && text(value.theme), 'Invalid viewport conditions.')
  for (const key of ['args', 'globals', 'themeReady']) requireThat(value[key] === undefined || typeof value[key] === 'string', 'Invalid story conditions.')
  requireThat(value.theme === 'default' || (text(value.globals) && text(value.themeReady)), 'A named theme needs globals and a ready marker.')
}
export function caseVariants(item: StoryCase): Variant[] {
  return [...DEFAULT_VARIANTS.filter((d) => !item.variants?.some((v) => v.id === d.id)), ...(item.variants ?? [])]
}
function sameVariant(a: Variant, b: Variant): boolean {
  return (['id', 'width', 'height', 'theme', 'args', 'globals', 'themeReady'] as const).every((key) => a[key] === b[key])
}
function sameCase(a: StoryCase, b: StoryCase): boolean {
  return (['id', 'screen', 'state', 'storyId', 'ready'] as const).every((key) => a[key] === b[key]) && JSON.stringify(a.proposed) === JSON.stringify(b.proposed)
}
export function storyPath(item: Pick<StoryCase, 'storyId'>, view: Variant): string {
  const query = new URLSearchParams({ id: item.storyId, viewMode: 'story' })
  if (view.args !== undefined) query.set('args', view.args)
  if (view.globals !== undefined) query.set('globals', view.globals)
  return `/iframe.html?${query}`
}

/** Fail closed before a report can supply a frame URL, pin target or enabled approval. */
export function parseReport(raw: unknown, revision: string, companionOrigin: string): StoryReport {
  requireThat(id(revision) && plain(raw) && raw.v === 1 && raw.revision === revision, 'The report does not belong to this revision.')
  requireThat(raw.mode === 'review' || raw.mode === 'compare', 'Unknown review mode.')
  requireThat(typeof raw.origin === 'string' && /^http:\/\/127\.0\.0\.1:[0-9]+$/.test(raw.origin), 'Preview must use a separate local origin.')
  const port = Number(raw.origin.slice(raw.origin.lastIndexOf(':') + 1))
  requireThat(port >= 1 && port <= 65535, 'Invalid local preview port.')
  const origin = new URL(raw.origin)
  requireThat(origin.origin !== new URL(companionOrigin).origin, 'Preview must use a separate local port.')
  requireThat(text(raw.environment) && Array.isArray(raw.inventory) && Array.isArray(raw.views) && raw.inventory.length <= 1000 && raw.views.length <= 10000, 'Missing capture conditions or coverage.')
  const cases = new Map<string, StoryCase>()
  const names = new Set<string>()
  for (const item of raw.inventory) {
    requireThat(plain(item) && id(item.id) && text(item.screen) && text(item.state) && typeof item.storyId === 'string' && /^[a-zA-Z0-9_-]+$/.test(item.storyId) && text(item.ready) && Array.isArray(item.proposed) && item.proposed.every(text), 'Invalid named example.')
    requireThat(!cases.has(item.id) && !names.has(JSON.stringify([item.screen, item.state])), 'Duplicate named example.')
    requireThat(item.variants === undefined || Array.isArray(item.variants), 'Invalid variants.')
    const ids = new Set<string>()
    for (const v of item.variants ?? []) {
      variant(v)
      requireThat(!ids.has(v.id), 'Duplicate viewport.')
      ids.add(v.id)
      const base = DEFAULT_VARIANTS.find((d) => d.id === v.id)
      requireThat(!base || sameVariant(base, v), 'Default viewport conditions changed.')
    }
    cases.set(item.id, item as unknown as StoryCase)
    names.add(JSON.stringify([item.screen, item.state]))
  }
  const pairs = new Set<string>()
  for (const row of raw.views) {
    requireThat(plain(row) && id(row.id), 'Invalid capture.')
    variant(row.variant)
    const item = cases.get(row.id)
    requireThat(item && sameCase(item, row as unknown as StoryCase), 'Capture does not match the declared example.')
    requireThat(caseVariants(item).some((v) => sameVariant(v, row.variant as Variant)), 'Capture conditions do not match inventory.')
    const key = `${row.id}/${row.variant.id}`
    requireThat(!pairs.has(key), 'Duplicate capture.')
    pairs.add(key)
    requireThat(typeof row.storyPath === 'string' && row.storyPath.startsWith('/iframe.html?') && !row.storyPath.includes('#'), 'Invalid story path.')
    const actualPath = new URL(row.storyPath, origin)
    const expectedPath = new URL(storyPath(item, row.variant), origin)
    requireThat(actualPath.origin === origin.origin && actualPath.pathname === '/iframe.html' && [...actualPath.searchParams].length === [...expectedPath.searchParams].length && [...expectedPath.searchParams].every(([key, val]) => actualPath.searchParams.getAll(key).length === 1 && actualPath.searchParams.get(key) === val), 'Story path does not match the selected example.')
    for (const key of ['expected', 'actual', 'diff']) requireThat(row[key] === undefined || (typeof row[key] === 'string' && HASH.test(row[key] as string)), 'Invalid image digest.')
    requireThat(row.changedPixels === undefined || (Number.isSafeInteger(row.changedPixels) && Number(row.changedPixels) >= 0), 'Invalid changed pixel count.')
    if (row.status === 'unverified') requireThat(text(row.error) && row.diff === undefined && row.changedPixels === undefined && (raw.mode === 'compare' ? !!row.expected : row.actual === undefined), 'Unverified capture needs a reason and any approved baseline, not a comparison result.')
    else if (raw.mode === 'review') requireThat(row.status === 'ready' && row.expected && !row.actual && !row.diff && row.error === undefined && row.changedPixels === undefined, 'Review capture lacks frozen evidence.')
    else requireThat((row.status === 'match' || row.status === 'changed') && row.expected && row.actual && row.error === undefined && (row.status === 'changed' ? !!row.diff : !row.diff && (row.changedPixels === undefined || row.changedPixels === 0)), 'Comparison evidence does not support its result.')
  }
  requireThat(pairs.size === [...cases.values()].reduce((n, c) => n + caseVariants(c).length, 0), 'Required capture coverage is missing.')
  return raw as unknown as StoryReport
}
export function reportURL(revision: string, token: string): string {
  if (!id(revision)) throw new Error('Invalid revision.')
  return `/_quirk/storybook/${revision}/report.json?t=${encodeURIComponent(token)}`
}
export function imageURL(revision: string, digest: string, token: string): string {
  if (!id(revision) || !HASH.test(digest)) throw new Error('Invalid image reference.')
  return `/_quirk/storybook/${revision}/images/${digest}.png?t=${encodeURIComponent(token)}`
}
export const previewURL = (report: StoryReport, view: StoryView) => `${report.origin}${view.storyPath}#quirk=${encodeURIComponent(view.ready)}`
export function pinBlock(revision: string, view: StoryView, x: number, y: number): string {
  const clamp = (n: number) => Math.min(1000, Math.max(0, Math.round(Number.isFinite(n) ? n : 500)))
  return `story:${revision}/${pairKey(view)}/x${clamp(x)}-y${clamp(y)}`
}
export function parsePin(block: string): { revision: string; id: string; variant: string; x: number; y: number } | null {
  const m = /^story:([a-z0-9-]{1,40})\/([a-z0-9-]{1,40})\/([a-z0-9-]{1,40})\/x(\d{1,4})-y(\d{1,4})$/.exec(block)
  return m && Number(m[4]) <= 1000 && Number(m[5]) <= 1000 ? { revision: m[1], id: m[2], variant: m[3], x: Number(m[4]), y: Number(m[5]) } : null
}
export function needsReply(thread: Thread): boolean {
  let lastUser = -1
  thread.messages.forEach((m, i) => { if (m.from === 'user') lastUser = i })
  return lastUser >= 0 && !thread.messages.slice(lastUser + 1).some((m) => m.from === 'agent')
}
export function verdictAllowed(report: StoryReport | null, verdict: Verdict, seen: ReadonlySet<string>, threads: Thread[], broken: ReadonlySet<string> = new Set()): boolean {
  if (['skip', 'offline'].includes(verdict)) return !report || report.mode === 'review'
  if (verdict === 'retry') return true
  if (!report || report.views.length === 0) return false
  if (report.mode === 'compare') {
    if (verdict === 'restore' || verdict === 'revise') return report.views.some((v) => v.status === 'changed')
    return verdict === 'continue' && broken.size === 0 && report.views.every((v) => v.status === 'match')
  }
  if (verdict === 'needs-changes') return true
  return verdict === 'looks-right' && broken.size === 0 && report.views.every((v) => v.status === 'ready' && seen.has(pairKey(v))) && !threads.some((t) => parsePin(t.block_id)?.revision === report.revision && needsReply(t))
}
export function fitViewport(width: number, height: number, availableWidth: number, availableHeight = 760) {
  const scale = Math.max(0.01, Math.min(1, availableWidth / width, availableHeight / height))
  return { scale, width: width * scale, height: height * scale }
}
export function reviewDuringRun(search: string, step: { kind: string; id: string } | null, state: string | undefined, submitted: string | null): boolean {
  return pickPage(search, false) === 'brainstorm' && step?.kind === 'storybook-review' && state === 'open' && submitted !== step.id
}

export type PreviewState = 'loading' | 'ready' | 'error'
/** Own all frame listeners and timers as one releasable lease. Load is deliberately not a readiness signal. */
export function watchPreview(host: Pick<Window, 'addEventListener' | 'removeEventListener'>, source: MessageEventSource, origin: string, path: string, onState: (state: PreviewState) => void, clock = { now: () => Date.now(), every: (fn: () => void) => setInterval(fn, 250), clear: (timer: ReturnType<typeof setInterval>) => clearInterval(timer) }): () => void {
  let last = clock.now()
  let state: PreviewState = 'loading'
  const update = (next: PreviewState) => { if (next !== state) { state = next; onState(next) } }
  onState('loading')
  const receive = (event: MessageEvent) => {
    if (event.source !== source || event.origin !== new URL(origin).origin || !plain(event.data) || event.data.type !== 'quirk-story-ready' || event.data.path !== path) return
    last = clock.now()
    update('ready')
  }
  host.addEventListener('message', receive as EventListener)
  const timer = clock.every(() => { if (clock.now() - last >= 6000) update('error') })
  return () => { host.removeEventListener('message', receive as EventListener); clock.clear(timer) }
}

/** Serializes conflicting verdict/comment mutations; rejected requests retain the caller's feedback. */
export function createReviewTransport(actions: { submit(payload: Record<string, unknown>): Promise<PostResult>; send(type: 'comment', payload: Record<string, unknown>): Promise<PostResult> }) {
  let busy = false
  let submitted = false
  return {
    get locked() { return busy || submitted },
    async post(type: 'submit' | 'comment', payload: Record<string, unknown>): Promise<PostResult> {
      if (busy || submitted) return 'error'
      busy = true
      try {
        const result = await (type === 'submit' ? actions.submit(payload) : actions.send('comment', payload))
        if (type === 'submit' && result === 'ok') submitted = true
        return result
      } catch { return 'error' } finally { busy = false }
    },
  }
}
