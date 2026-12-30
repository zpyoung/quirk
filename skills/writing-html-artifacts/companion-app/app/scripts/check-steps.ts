import { readdir, readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { annotateSectionHtml } from '../src/section-blocks'
import { ShellView } from '../src/shell'
import type { Actions, Snapshot, Status, Step } from '../src/types'
import { StepArea } from '../src/views/step-area'

const appRoot = fileURLToPath(new URL('../', import.meta.url))
const fixtureDir = resolve(appRoot, '../fixtures/steps/valid')

const failures: string[] = []
const fail = (where: string, message: string) => failures.push(`${where}: ${message}`)
const same = (actual: unknown[], expected: unknown[], what: string) => {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) fail('design paragraphs', `${what}: got ${JSON.stringify(actual)}`)
}

const actions: Actions = {
  submit: async () => 'ok',
  send: async () => 'ok',
  saveDraft: async () => 'ok',
}

function snapshot(step: Step | null, extra: Partial<Snapshot> = {}): Snapshot {
  return {
    rev: 1,
    mode: 'app',
    step,
    step_state: 'open',
    status: null,
    stages: [
      { id: 'context', state: 'done' },
      { id: 'questions', state: 'current' },
    ],
    decisions: [{ id: 'd1', stage: 'context', area: 'scope', label: 'Scope', value: 'Narrow', status: 'assumed' }],
    chat: [],
    threads: [],
    review_registered: false,
    ...extra,
  }
}

function render(snap: Snapshot): string {
  return renderToStaticMarkup(createElement(StepArea, { snapshot: snap, token: 'tok', actions }))
}

function renderShell(snap: Snapshot): string {
  return renderToStaticMarkup(
    createElement(ShellView, { snapshot: snap, token: 'tok', actions, paused: false, submittedStepId: null, openStage: null, onOpenStage: () => {} }),
  )
}

/** Markup for each block whose id starts with `prefix`, each running to the next block id of any kind in `stopAt`. */
function blockChunks(html: string, prefix: string, stopAt: string): string[] {
  const marker = `data-block-id="${prefix}`
  const out: string[] = []
  let at = html.indexOf(marker)
  while (at !== -1) {
    const next = html.indexOf(stopAt, at + marker.length)
    out.push(html.slice(at, next === -1 ? undefined : next))
    at = html.indexOf(marker, at + marker.length)
  }
  return out
}

interface FixtureStep {
  kind: string
  title: string
  questions?: {
    id: string
    type: 'single' | 'multi' | 'text'
    recommended?: string
    options?: { id: string; label: string }[]
  }[]
}

function checkQuestions(name: string, fixture: FixtureStep, html: string) {
  if (/<input[^>]*\schecked[\s=>]/.test(html)) fail(name, 'an option input is rendered checked')
  for (const question of fixture.questions ?? []) {
    const where = `${name} question ${question.id}`
    const block = blockChunks(html, `question:${question.id}"`, 'data-block-id="question:')[0] ?? ''
    if (!block) {
      fail(where, 'no data-block-id="question:<id>" block')
      continue
    }
    if (question.type === 'text') {
      if (!/<textarea/.test(block)) fail(where, 'text question has no textarea')
      if (/type="(radio|checkbox)"/.test(block)) fail(where, 'text question renders option inputs')
      continue
    }
    if (!new RegExp(`<label[^>]*for="[^"]*-other"[^>]*>Other</label>\\s*<input[^>]*type="text"`).test(block)) {
      fail(where, 'no Other text input')
    }
    if (question.recommended) {
      const options = blockChunks(block, `option:${question.id}/`, 'data-block-id="')
      if (!options[0]?.includes(`option:${question.id}/${question.recommended}"`)) fail(where, 'recommended option is not rendered first')
      if (!options[0]?.includes('(Recommended)')) fail(where, 'first option is not labeled "(Recommended)"')
      if (options.slice(1).some((chunk) => chunk.includes('(Recommended)'))) fail(where, 'a non-recommended option is labeled "(Recommended)"')
    }
    if (!/>Skip</.test(block)) fail(where, 'no Skip control')
  }
}

function checkKind(name: string, step: FixtureStep, html: string) {
  const has = (needle: RegExp | string, what: string) => {
    if (typeof needle === 'string' ? !html.includes(needle) : !needle.test(html)) fail(name, `missing ${what}`)
  }
  switch (step.kind) {
    case 'approaches':
      has('data-block-id="approach:', 'approach block ids')
      has('type="radio"', 'approach radio inputs')
      break
    case 'design-section':
      has(/Design \d+ of \d+/, '"Design N of M"')
      has('Looks right', 'Looks right control')
      has('Needs changes', 'Needs changes control')
      has('data-block-id="section:', 'section block ids')
      break
    case 'spec-review':
      has(/Sign off|\/_quirk\/review\?t=tok/, 'Sign off button or review iframe')
      break
    case 'mock-review':
      has('<iframe class="mock-frame" title="Mock review" src="/_quirk/mock/1?t=tok"', 'mock iframe with the versioned src')
      if (/<iframe[^>]*\ssandbox/.test(html)) fail(name, 'the mock iframe must not carry a sandbox attribute')
      if (html.includes('Looks right')) fail(name, 'the shell must not render a verdict bar for a mock review')
      break
    case 'edit-card':
      has('Confirm and redo', 'Confirm and redo button')
      has('Cancel', 'Cancel button')
      break
    case 'hand-off':
      has('data-block-id="choice:', 'choice block ids')
      has('Recommended', 'recommended marker')
      break
    default:
      break
  }
}

const files = (await readdir(fixtureDir)).filter((f) => f.endsWith('.json')).sort()
if (!files.length) fail('fixtures', `no fixtures found in ${fixtureDir}`)

for (const file of files) {
  const fixture = JSON.parse(await readFile(resolve(fixtureDir, file), 'utf8')) as FixtureStep
  const step = { ...fixture, id: `step-${file}`, nonce: 'nonce-1' } as unknown as Step
  let html = ''
  try {
    html = render(snapshot(step))
    renderShell(snapshot(step))
  } catch (error) {
    fail(file, `render threw: ${error instanceof Error ? error.message : String(error)}`)
    continue
  }
  if (!html.includes(`data-step-kind="${fixture.kind}"`)) fail(file, 'step view did not render')
  if (fixture.kind === 'questions') checkQuestions(file, fixture, html)
  else checkKind(file, fixture, html)
  const changed = (fixture as { changed?: { summary: string; blocks: string[] } }).changed
  if (changed) {
    if (!html.includes('What changed')) fail(file, 'missing the "What changed" banner')
    for (const block of changed.blocks) {
      if (!new RegExp(`data-block-id="${block}"[^>]*data-changed="true"|data-changed="true"[^>]*data-block-id="${block}"`).test(html)) {
        fail(file, `block ${block} is not highlighted`)
      }
    }
  }
}

// design paragraphs carry `section:<id>/p<n>`, 0-based in document order, from markdown, agent HTML and the diagram alike
{
  const section = (sections: unknown[], changed?: { summary: string; blocks: string[] }) =>
    render(snapshot({ id: 'sd', nonce: 'n', v: 1, kind: 'design-section', stage: 'design', title: 'T', index: 1, total: 1, sections, ...(changed ? { changed } : {}) } as unknown as Step))
  const ids = (html: string) => [...html.matchAll(/data-block-id="(section:[^"]*\/p\d+)"/g)].map((m) => m[1])
  const md = ['First paragraph.', '- a\n- b', '1. one\n2. two', '```\ncode\n```', '> quoted', '| h |\n|---|\n| c |', '## Heading', 'Last **one**.'].join('\n\n')
  const mdHtml = section([{ id: 'arch', title: 'Arch', body_md: md }])
  same(ids(mdHtml), ['p0', 'p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7'].map((p) => `section:arch/${p}`), 'markdown block ids')
  if (!/<p data-block-id="section:arch\/p0">First paragraph\.<\/p>/.test(mdHtml)) fail('design paragraphs', 'p0 is not the first paragraph')
  if (!/<li>a<\/li>/.test(mdHtml)) fail('design paragraphs', 'list items must not take block ids')
  same(ids(section([{ id: 'arch', title: 'Arch', body_md: md }])), ids(mdHtml), 'ids are not stable across renders')

  const agentHtml = '<p>One</p>\n<!-- note -->\n<ul><li><p>nested</p></li></ul><div class="a>b" data-x="1"><p>inner</p></div><q-flow summary="s"><span data-q-flow-node="a">A</span></q-flow><script>if (a < b) {}</script><img src="x"><table><tr><td>c</td></tr></table>'
  const htmlOnly = section([{ id: 'data', title: 'Data', body_html: agentHtml }])
  same(ids(htmlOnly), ['p0', 'p1', 'p2', 'p3', 'p4'].map((p) => `section:data/${p}`), 'agent HTML block ids')
  if (!/<q-flow data-block-id="section:data\/p3" summary="s">/.test(htmlOnly)) fail('design paragraphs', 'the q-flow container is not numbered')
  if (!/<div class="a>b" data-x="1"><p data-block-id="section:data\/p2">inner<\/p><\/div>/.test(htmlOnly)) fail('design paragraphs', 'a wrapper with ">" in an attribute is not numbered through to its paragraph')

  // paragraphs nested in wrapper elements are numbered one by one; the wrapper itself carries no id
  const annotate = (html: string, sectionId = 'arch', changed = new Set<string>()) => annotateSectionHtml(html, { sectionId, start: 0, changed })
  const wrapped = annotate('<div class="layout"><p>First paragraph.</p><p>Second paragraph.</p></div>')
  same(ids(wrapped.html), ['p0', 'p1'].map((p) => `section:arch/${p}`), 'nested paragraph ids')
  if (wrapped.count !== 2 || /<div[^>]*data-block-id/.test(wrapped.html)) fail('design paragraphs', 'a wrapper with numbered children must carry no id of its own')
  const deep = annotate('<section><article><h2>T</h2><p>a</p><ul><li><p>no</p></li></ul></article><aside><ol><li>x</li></ol><pre>c</pre><table><tr><td>t</td></tr></table><blockquote><p>q</p></blockquote><figure><img src="x"></figure></aside></section><h3>H</h3><q-flow><p>in</p></q-flow>')
  same(ids(deep.html), Array.from({ length: 10 }, (_, n) => `section:arch/p${n}`), 'deeply nested block ids')
  if (deep.count !== 10) fail('design paragraphs', `deeply nested count: ${deep.count}`)
  const order = [...deep.html.matchAll(/<(h2|p|ul|ol|pre|table|blockquote|figure|h3|q-flow) data-block-id/g)].map((m) => m[1])
  same(order, ['h2', 'p', 'ul', 'ol', 'pre', 'table', 'blockquote', 'figure', 'h3', 'q-flow'], 'nested blocks are not numbered in document order')
  if (/<p data-block-id="section:arch\/p\d+">(no|in)</.test(deep.html)) fail('design paragraphs', 'a leaf block must not number its own content')
  const leafWrapper = annotate('<div>just text</div><div><span>inline</span></div>')
  same(ids(leafWrapper.html), ['p0', 'p1'].map((p) => `section:arch/${p}`), 'wrappers without block children stay leaf blocks')
  const ownMarker = annotate('<div data-commentable="own"><p>a</p></div><p>b</p>')
  if (ownMarker.count !== 2 || !/<div data-commentable="own"><p data-block-id="section:arch\/p0">a<\/p><\/div><p data-block-id="section:arch\/p1">b/.test(ownMarker.html)) fail('design paragraphs', 'an agent-marked wrapper keeps its marker and its children are numbered')
  const changedWrapped = annotate('<div><p>a</p><p>b</p></div>', 'arch', new Set(['section:arch/p1']))
  if (!/data-block-id="section:arch\/p1" data-changed="true"/.test(changedWrapped.html) || /p0" data-changed/.test(changedWrapped.html)) fail('design paragraphs', 'a changed nested paragraph is not highlighted exactly')
  same(ids(annotate('<div class="layout"><p>a</p><p>b</p></div>').html), ids(wrapped.html), 'nested ids are not stable across renders')

  // a literal "<" in text is text, and later blocks keep their numbers
  const lt = annotate('<div>1 < 2</div><p>Next paragraph</p>')
  if (lt.count !== 2 || !/<p data-block-id="section:arch\/p1">Next paragraph<\/p>/.test(lt.html)) fail('design paragraphs', `a literal "<" broke later numbering: ${lt.html}`)
  const lt2 = annotate('<p>a < b and c <3 d</p><p>x<</p><ul><li>1</li></ul>')
  same(ids(lt2.html), ['p0', 'p1', 'p2'].map((p) => `section:arch/${p}`), 'several literal "<" characters')

  const mixed = section([{ id: 'x', title: 'X', body_md: 'a\n\nb', body_html: '<p>c</p><p data-commentable="own">d</p>', diagram: 'graph LR; A-->B' }])
  same(ids(mixed), ['p0', 'p1', 'p2', 'p4'].map((p) => `section:x/${p}`), 'markdown, agent HTML and diagram numbering')
  if (!/data-commentable="own"/.test(mixed) || /data-block-id="section:x\/p3"/.test(mixed)) fail('design paragraphs', 'an agent-marked block must keep its own id')

  const marked = section([{ id: 'arch', title: 'Arch', body_md: 'a\n\nb' }], { summary: 's', blocks: ['section:arch/p1'] })
  if (!/data-block-id="section:arch\/p1" data-changed="true"/.test(marked)) fail('design paragraphs', 'a changed paragraph is not highlighted')
  if (/data-block-id="section:arch\/p0" data-changed/.test(marked)) fail('design paragraphs', 'an unchanged paragraph is highlighted')
}

// the rail shows UX review only when the snapshot lists the stage; every other stage always renders
{
  const railLabels = (html: string) => [...html.matchAll(/class="rail-item"/g)].length
  const withoutUx = renderShell(snapshot(null))
  const withUx = renderShell(
    snapshot(null, {
      stages: [
        { id: 'context', state: 'done' },
        { id: 'ux-review', state: 'current' },
      ],
    }),
  )
  if (/UX review/.test(withoutUx)) fail('rail', 'a snapshot without ux-review in stages still shows the UX review stage')
  if (!/UX review/.test(withUx)) fail('rail', 'a snapshot with ux-review in stages does not show the UX review stage')
  if (railLabels(withUx) !== railLabels(withoutUx) + 1) fail('rail', 'ux-review should be the only stage that depends on the snapshot list')
  if (!/Brainstorm|Design/.test(withoutUx)) fail('rail', 'the other stages stopped rendering')
}

// Storybook metadata is loaded from protected evidence, not invented inside the step.
{
  const story: Step = { v: 1, id: 'story-review', nonce: 'n', stage: 'ux-review', kind: 'storybook-review', title: 'Project stories', revision: 'r1' }
  const loading = render(snapshot(story))
  if (!loading.includes('data-step-kind="storybook-review"') || !loading.includes('Preparing review')) fail('storybook', 'registered step does not show evidence loading')
  if (!loading.includes('Skip review') || !loading.includes('Use offline review')) fail('storybook', 'missing non-approval fallback choices')
  if (render(snapshot(story, { step_state: 'submitted' })).includes('data-step-kind="storybook-review"')) fail('storybook', 'submitted review remains actionable')
}

// A round uses question IDs for links and keeps authored experiment controls outside the response form.
{
  const step: Step = {
    id: 'round-2', nonce: 'n', v: 1, stage: 'questions', kind: 'questions', title: 'Round 2',
    questions: Array.from({ length: 18 }, (_, n) => ({
      id: `q${n}`, type: 'text', header: n % 2 ? 'Renewals' : 'Cancellation', prompt: `Question ${n}`,
      ...(n === 0 ? { context: 'Morgan cancels <today>.', why: 'It changes access tomorrow.',
        content_html: '<button>Move cancellation date</button>' } : {}),
    })),
  }
  const html = render(snapshot(step, { draft: { answers: { q0: { text: 'Later' }, q1: { skipped: true } }, anchor: 'q1' } }))
  for (const text of ['18 ready', '1 answered', '1 skipped', '16 unanswered', 'Next unanswered',
    'Morgan cancels &lt;today&gt;.', 'It changes access tomorrow.', '1. Cancellation', '2. Renewals']) {
    if (!html.includes(text)) fail('long round', `missing ${text}`)
  }
  if (blockChunks(html, 'question:', 'data-block-id="').length !== 18) fail('long round', 'not every question is rendered')
  if (html.indexOf('Question 16') > html.indexOf('Question 1</legend>')) {
    fail('long round', 'topics are not grouped')
  }
  if (/<form\b[^>]*>[\s\S]*Move cancellation date[\s\S]*<\/form>/.test(html)) fail('long round', 'preview button can trigger answer submission')

  const graph = renderShell(snapshot(step, { decisions: [
    { id: 'term', stage: 'questions', area: 'Cancellation', label: 'Access <today>', value: 'Until expiry', status: 'confirmed', kind: 'term' },
    { id: 'q0', stage: 'questions', area: 'Cancellation', label: 'When access ends', value: '', status: 'open', depends_on: ['term'] },
    { id: 'follow', stage: 'questions', area: 'Renewals', label: 'Restore renewal', value: '', status: 'open', depends_on: ['q0'] },
    { id: 'unknown', stage: 'questions', area: 'Renewals', label: 'Credit rules', value: 'Need research', status: 'open', kind: 'unknown' },
  ] }))
  for (const text of ['Glossary', 'Access &lt;today&gt;', 'Agreed', 'Blocked', 'When access ends', 'Restore renewal', 'Unknowns', 'Credit rules']) {
    if (!graph.includes(text)) fail('decision map', `missing ${text}`)
  }
}

const waitingStatus: Status = { text: 'Checking approaches', progress: '2/3', interruptible: true, started_at: new Date().toISOString() }
const waiting = render(snapshot(null, { status: waitingStatus }))
if (!waiting.includes('Continue without the rest')) fail('waiting', 'no "Continue without the rest" button when interruptible')
if (!waiting.includes('2 of 3')) fail('waiting', 'progress is not shown as "2 of 3"')
if (!waiting.includes('Checking approaches')) fail('waiting', 'status text is missing')
const quiet = render(snapshot(null, { status: { ...waitingStatus, interruptible: false } }))
if (quiet.includes('Continue without the rest')) fail('waiting', 'Continue button shown when not interruptible')
const submitted = render(snapshot({ ...(JSON.parse(await readFile(resolve(fixtureDir, 'questions-single.json'), 'utf8')) as object), id: 's', nonce: 'n' } as unknown as Step, { step_state: 'submitted', status: waitingStatus }))
if (!submitted.includes('Continue without the rest')) fail('waiting', 'a submitted step does not show the waiting view')

if (failures.length) {
  console.error(`steps-check failed:\n${failures.map((f) => `  - ${f}`).join('\n')}`)
  process.exitCode = 1
} else {
  console.log(`steps-check passed: ${files.length} step fixtures plus Storybook loading and waiting views rendered.`)
}
