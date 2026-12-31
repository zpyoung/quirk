import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Step, Thread } from '../types'
import { ThreadList } from '../comments'
import { FormError, StepFrame, type ViewProps } from './common'
import { createReviewTransport, fitViewport, imageURL, needsReply, pairKey, parsePin, parseReport, pinBlock, previewURL, reportURL, verdictAllowed, watchPreview, type PreviewState, type StoryReport, type StoryView, type Verdict } from './storybook-model'

type StoryStep = Extract<Step, { kind: 'storybook-review' }>
type Props = ViewProps<StoryStep>

export function StorybookView(props: Props) {
  const [report, setReport] = useState<StoryReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    let active = true
    const timer = setTimeout(() => controller.abort(), 15000)
    setLoading(true)
    setError(null)
    void (async () => {
      try {
        const response = await fetch(reportURL(props.step.revision, props.token), { signal: controller.signal, cache: 'no-store', credentials: 'same-origin', redirect: 'error' })
        if (!response.ok) throw new Error('The registered report is unavailable. Reload it or request fresh captures.')
        const raw: unknown = await response.json()
        const next = parseReport(raw, props.step.revision, location.origin)
        if (active) setReport(next)
      } catch {
        if (active) setError('Could not load valid review evidence for this version. Existing feedback is retained. Reload the report or request a new capture.')
      } finally {
        clearTimeout(timer)
        if (active) setLoading(false)
      }
    })()
    return () => { active = false; clearTimeout(timer); controller.abort() }
  }, [props.step.revision, props.token, attempt])
  return <StorybookPanel {...props} report={report} loading={loading} error={error} reload={() => setAttempt((n) => n + 1)} />
}

interface PanelProps extends Props { report: StoryReport | null; loading?: boolean; error?: string | null; reload?(): void }

// Use the validated local build, not the canvas URL with its companion-only readiness fragment.
function managerURL(report: StoryReport, view: StoryView) {
  const url = new URL(`/?path=/story/${view.storyId}`, report.origin)
  const { args, globals } = view.variant
  if (args !== undefined) url.searchParams.set('args', args)
  if (globals !== undefined) url.searchParams.set('globals', globals)
  return url.href
}

/** The real report-driven view, also used directly by the focused protocol checks. */
export function StorybookPanel({ step, changed, token, actions, threads = [], report, loading = false, error = null, reload }: PanelProps) {
  const uid = useId()
  const [selected, setSelected] = useState('')
  const [tab, setTab] = useState<'live' | 'images'>('live')
  const [commentMode, setCommentMode] = useState(false)
  const [highlight, setHighlight] = useState(true)
  const [reset, setReset] = useState(0)
  const [seen, setSeen] = useState<Set<string>>(() => new Set())
  const [broken, setBroken] = useState<Set<string>>(() => new Set())
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const transport = useMemo(() => createReviewTransport(actions), [actions])
  const compare = report?.mode === 'compare'
  const view = report?.views.find((v) => pairKey(v) === selected) ?? report?.views[0]
  const locked = busy || accepted
  const activeReport = !loading && !error ? report : null
  const reviewThreads = threads.filter((t) => parsePin(t.block_id))
  const unanswered = reviewThreads.filter((t) => parsePin(t.block_id)?.revision === step.revision && needsReply(t)).length
  const selectView = (next: StoryView) => { setSelected(pairKey(next)); setReset(0) }
  const submit = async (verdict: Verdict) => {
    if (locked || !verdictAllowed(activeReport, verdict, seen, reviewThreads, broken)) return
    setBusy(true)
    setActionError(null)
    const result = await transport.post('submit', { verdict, ...(comment.trim() ? { comment: comment.trim() } : {}) })
    setBusy(false)
    if (result === 'ok') setAccepted(true)
    else setActionError(result === 'superseded' ? 'This review has moved on. Your feedback is still here; wait for the current version.' : 'The action was rejected or could not be sent. Your feedback is still here. Check the connection and try again.')
  }
  const markImage = (row: StoryView, role: string, ok: boolean) => {
    const key = `${pairKey(row)}:${role}`
    setBroken((old) => { const next = new Set(old); if (ok) next.delete(key); else next.add(key); return next })
    if (role === 'expected') setSeen((old) => { const next = new Set(old); if (ok && row.status === 'ready') next.add(pairKey(row)); else next.delete(pairKey(row)); return next })
  }
  const verdict = (value: Verdict, label: string, primary = false) => <button type="button" className={primary ? 'sb-primary' : ''} disabled={locked || !verdictAllowed(activeReport, value, seen, reviewThreads, broken)} onClick={() => void submit(value)}>{label}</button>
  const screens = [...new Set(report?.views.map((v) => v.screen))]
  const states = [...new Set(report?.views.filter((v) => v.screen === view?.screen).map((v) => v.state))]
  const variants = report?.views.filter((v) => v.screen === view?.screen && v.state === view?.state) ?? []
  const choose = (screen: string, state?: string, variant?: string) => {
    const candidates = report?.views.filter((v) => v.screen === screen && (!state || v.state === state)) ?? []
    const next = candidates.find((v) => v.variant.id === (variant ?? view?.variant.id)) ?? candidates[0]
    if (next) selectView(next)
  }
  const contentTitle = compare ? 'App comparison' : tab === 'live' ? 'Story preview' : 'Approval images'
  return <StepFrame step={step} changed={changed}>
    <section className="sb-review" aria-label="Storybook review" aria-busy={loading || busy}>
      <div className="sb-heading"><div><p className="sb-eyebrow">{compare ? 'Implementation check' : 'Project stories · sample interactions only'}</p><h2>{contentTitle}</h2></div><span className="sb-version">Version {step.revision}</span></div>
      {!compare ? <nav className="sb-tabs" aria-label="Review screens">
        <button type="button" aria-pressed={tab === 'live'} onClick={() => { setTab('live'); setCommentMode(false) }}>Story preview</button>
        <button type="button" aria-pressed={tab === 'images'} onClick={() => setTab('images')}>Approval images</button>
      </nav> : null}
      {loading ? <div className="sb-notice" role="status"><strong>Preparing review</strong><p>Loading this version’s registered images and named view coverage. Exact approval is paused.</p></div> : null}
      {error ? <div className="sb-notice sb-warning" role="alert"><strong>Review evidence unavailable</strong><p>{error}</p><button type="button" disabled={locked} onClick={reload}>Reload report</button></div> : null}
      {report && view ? <>
        <div className="sb-selectors">
          <div><label htmlFor={`${uid}-screen`}>Screen</label><select id={`${uid}-screen`} value={view.screen} onChange={(e) => choose(e.target.value)}>{screens.map((s) => <option key={s}>{s}</option>)}</select></div>
          <div><label htmlFor={`${uid}-state`}>State</label><select id={`${uid}-state`} value={view.state} onChange={(e) => choose(view.screen, e.target.value)}>{states.map((s) => <option key={s}>{s}</option>)}</select></div>
          <div><label htmlFor={`${uid}-view`}>View</label><select id={`${uid}-view`} value={view.variant.id} onChange={(e) => choose(view.screen, view.state, e.target.value)}>{variants.map((v) => <option key={v.variant.id} value={v.variant.id}>{v.variant.id} · {v.variant.width} × {v.variant.height} · {v.variant.theme}</option>)}</select></div>
        </div>
        <div className="sb-meta"><strong>{view.screen} / {view.state}</strong><span>Story: {view.storyId}</span><span>{view.variant.width} × {view.variant.height} CSS px · {view.variant.theme}</span><span>Status: {view.status}</span></div>
        {view.proposed.length ? <p className="sb-proposed"><strong>Proposed UI:</strong> {view.proposed.join(', ')}</p> : <p className="sb-muted">No proposed components listed for this example.</p>}
        {activeReport?.mode === 'review' && <div className="sb-manager">
          <a href={managerURL(activeReport, view)} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">Open in local Storybook</a>
          <span className="sb-muted">Explore stories and controls in a new tab. Return here to comment on and approve the captured views.</span>
        </div>}
        {view.status === 'unverified' ? <div className="sb-notice sb-warning" role="alert"><strong>{compare ? 'Comparison unverified' : 'Capture failed'}</strong><p>{view.error}</p>{view.expected ? <p>Last good image is read-only, not approval of this attempt.</p> : <p>No image is available for this view.</p>}{verdict('retry', 'Retry captures')}</div> : null}
        <details className="sb-conditions"><summary>Capture conditions</summary><p>{report.environment}</p><p>Ready marker: <code>{view.ready}</code></p>{view.variant.themeReady ? <p>Theme marker: <code>{view.variant.themeReady}</code></p> : null}<p>Story path: <code>{view.storyPath}</code></p></details>
        {compare ? <>
          <p className={`sb-result sb-${view.status}`} role="status">{view.status === 'match' ? 'Exact match · zero changed pixels' : view.status === 'changed' ? `Changed · ${view.changedPixels === undefined ? 'image dimensions or pixels differ' : `${view.changedPixels} changed pixels`}` : 'Unverified · completion blocked'}</p>
          {view.diff ? <label className="sb-toggle"><input type="checkbox" checked={highlight} onChange={(e) => setHighlight(e.target.checked)} />Highlight differences</label> : null}
          <div className="sb-comparison">
            <Capture report={report} view={view} digest={view.expected} token={token} label="Approved" onResult={(ok) => markImage(view, 'expected', ok)} />
            <Capture report={report} view={view} digest={view.actual} overlay={highlight ? view.diff : undefined} token={token} label="App" onResult={(ok) => markImage(view, 'actual', ok)} onOverlayResult={(ok) => markImage(view, 'diff', ok)} />
          </div>
          <p className="sb-muted">The approved target is unchanged. Restore and recheck, or request explicit sign-off on a new revision. Behavior tests are separate.</p>
        </> : <>
          <div className="sb-toolbar">
            <button type="button" aria-pressed={!commentMode} onClick={() => setCommentMode(false)}>Inspect</button>
            <button type="button" aria-pressed={commentMode} onClick={() => { setTab('images'); setCommentMode(true) }}>Comment on frozen image</button>
            {tab === 'live' ? <button type="button" disabled={locked} onClick={() => setReset((n) => n + 1)}>Reset example</button> : null}
          </div>
          {tab === 'live' && !commentMode && view.status === 'ready' && !error && !loading ? <LivePreview key={`${step.revision}/${pairKey(view)}/${reset}`} report={report} view={view} fallback={<Capture report={report} view={view} digest={view.expected} token={token} label="Last captured image · read-only" />} onRetry={() => setReset((n) => n + 1)} /> : null}
          <div hidden={tab === 'live' && !commentMode && view.status === 'ready' && !error && !loading}>
            <FrozenNotes report={report} view={view} token={token} threads={reviewThreads} commentMode={commentMode && !loading && !error} visible={!(tab === 'live' && !commentMode && view.status === 'ready' && !error && !loading)} locked={locked} transport={transport} onBusy={setBusy} onError={setActionError} onImage={(ok) => markImage(view, 'expected', ok)} />
          </div>
        </>}
        <section className="sb-coverage" aria-label="Required view coverage"><h3>{compare ? 'Comparison coverage' : 'Required approval images'}</h3>
          <p>{report.views.length} required views · {compare ? `${report.views.filter((v) => v.status === 'match').length} matched · ${report.views.filter((v) => v.status === 'changed').length} changed · ${report.views.filter((v) => v.status === 'unverified').length} unverified` : `${seen.size} inspected · ${unanswered} threads awaiting reply`}</p>
          <ul>{report.views.map((row) => <li key={pairKey(row)}><button type="button" aria-current={pairKey(row) === pairKey(view) ? 'true' : undefined} onClick={() => { selectView(row); setTab('images') }}><span>{row.screen} / {row.state}</span><span>{row.variant.id} · {row.variant.theme}</span><strong>{row.status}{seen.has(pairKey(row)) ? ' · inspected' : ''}{[...broken].some((key) => key.startsWith(`${pairKey(row)}:`)) ? ' · image unavailable' : ''}</strong></button></li>)}</ul>
        </section>
      </> : !loading && !error ? <div className="sb-notice"><strong>{compare ? 'App screen not available yet' : tab === 'images' ? 'No approval images yet' : 'No local story preview yet'}</strong><p>{compare ? 'Ask the agent to capture the built app route. An unavailable view cannot pass.' : 'Ask the agent to prepare named stories and approval images. Setup requires your permission; offline review remains available.'}</p>{verdict('retry', compare ? 'Request app comparison' : 'Prepare images')}</div> : null}
      {compare ? null : <p className="sb-muted">Inspect every required frozen image before exact sign-off. Every review pin needs an agent reply after its latest message.</p>}
      <div className="sb-feedback"><label htmlFor={`${uid}-feedback`}>Review feedback (optional)</label><textarea id={`${uid}-feedback`} rows={3} maxLength={4000} value={comment} disabled={locked} onChange={(e) => setComment(e.target.value)} /></div>
      <FormError message={actionError} />
      {accepted ? <p role="status">Response sent. Waiting for the agent…</p> : null}
      <div className="sb-actions">{compare ? <>{verdict('continue', 'Continue', true)}{report?.views.some((v) => v.status === 'changed') ? <>{verdict('restore', 'Restore approved look')}{verdict('revise', 'Review new look')}</> : null}{verdict('retry', 'Retry comparison')}</> : <>{verdict('looks-right', 'Looks right', true)}{verdict('needs-changes', 'Needs changes')}{verdict('retry', 'Retry captures')}{verdict('offline', 'Use offline review')}{verdict('skip', 'Skip review')}</>}</div>
      <p className="sb-muted">{compare ? 'Continue requires every comparison to match. No action silently replaces an approval.' : 'Offline and Skip do not grant exact approval. Retry requests a fresh version from the agent.'}</p>
    </section>
  </StepFrame>
}

function Viewport({ view, children }: { view: StoryView; children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null)
  const [available, setAvailable] = useState(0)
  useEffect(() => {
    const element = root.current
    if (!element) return
    const observer = new ResizeObserver(() => setAvailable(element.clientWidth))
    observer.observe(element)
    setAvailable(element.clientWidth)
    return () => observer.disconnect()
  }, [])
  const size = fitViewport(view.variant.width, view.variant.height, available)
  return <div ref={root} className="sb-viewport"><div className="sb-scaled-space" style={{ width: size.width, height: size.height }}><div className="sb-true-size" style={{ width: view.variant.width, height: view.variant.height, transform: `scale(${size.scale})` }}>{children}</div></div></div>
}

function LivePreview({ report, view, fallback, onRetry }: { report: StoryReport; view: StoryView; fallback: ReactNode; onRetry(): void }) {
  const frame = useRef<HTMLIFrameElement>(null)
  const [state, setState] = useState<PreviewState>('loading')
  useEffect(() => {
    const source = frame.current?.contentWindow
    if (!source) return
    return watchPreview(window, source, report.origin, view.storyPath, setState)
  }, [report.origin, view.storyPath])
  return <section aria-label="Live project example">
    <p role="status">{state === 'ready' ? 'Live example ready · interactions use sample data' : state === 'loading' ? 'Loading named example, project shell, fonts and images…' : 'Preview disconnected or timed out. The captured view below is read-only.'}</p>
    {state === 'error' ? <button type="button" onClick={onRetry}>Retry live preview</button> : null}
    <div className="sb-live" hidden={state === 'error'} inert={state !== 'ready'}><Viewport view={view}><iframe ref={frame} title={`${view.screen} — ${view.state}, ${view.variant.id}`} src={previewURL(report, view)} width={view.variant.width} height={view.variant.height} sandbox="allow-scripts allow-same-origin" referrerPolicy="no-referrer" onError={() => setState('error')} /></Viewport>{state !== 'ready' ? <div className="sb-loading-cover" aria-hidden="true">Preparing project example…</div> : null}</div>
    {state === 'error' ? fallback : null}
  </section>
}

function Capture({ report, view, digest, overlay, token, label, onResult, onOverlayResult }: { report: StoryReport; view: StoryView; digest?: string; overlay?: string; token: string; label: string; onResult?(ok: boolean): void; onOverlayResult?(ok: boolean): void }) {
  const [failed, setFailed] = useState(false)
  const [overlayFailed, setOverlayFailed] = useState(false)
  const valid = (image: HTMLImageElement) => image.naturalWidth === view.variant.width && image.naturalHeight === view.variant.height
  return <figure className="sb-capture" key={digest}><figcaption>{label}</figcaption>{digest ? <div className="sb-image-stack" style={{ aspectRatio: `${view.variant.width}/${view.variant.height}` }}>
    <img key={`capture:${digest}`} src={imageURL(report.revision, digest, token)} alt={`${label}: ${view.screen}, ${view.state}, ${view.variant.id}`} width={view.variant.width} height={view.variant.height} draggable={false} onLoad={(e) => { const ok = valid(e.currentTarget); setFailed(!ok); onResult?.(ok) }} onError={() => { setFailed(true); onResult?.(false) }} />
    {overlay ? <img key={`diff:${overlay}`} className="sb-diff-image" src={imageURL(report.revision, overlay, token)} alt="Difference highlight" draggable={false} onLoad={(e) => { const ok = valid(e.currentTarget); setOverlayFailed(!ok); onOverlayResult?.(ok) }} onError={() => { setOverlayFailed(true); onOverlayResult?.(false) }} /> : null}
  </div> : <p>No image available.</p>}{failed || (overlay && overlayFailed) ? <p role="alert">Image unavailable or wrong size. Reload the report or request fresh captures.</p> : null}</figure>
}

interface NoteDraft { x: number; y: number; text: string; thread?: string }
function FrozenNotes({ report, view, token, threads, commentMode, visible, locked, transport, onBusy, onError, onImage }: { report: StoryReport; view: StoryView; token: string; threads: Thread[]; commentMode: boolean; visible: boolean; locked: boolean; transport: ReturnType<typeof createReviewTransport>; onBusy(value: boolean): void; onError(message: string | null): void; onImage(ok: boolean): void }) {
  const uid = useId()
  const [drafts, setDrafts] = useState<Record<string, NoteDraft>>({})
  const [loaded, setLoaded] = useState<Record<string, boolean>>({})
  const key = pairKey(view)
  const draft = drafts[key] ?? { x: 500, y: 500, text: '' }
  const onImageRef = useRef(onImage)
  onImageRef.current = onImage
  useEffect(() => { if (visible && loaded[key] !== undefined) onImageRef.current(loaded[key]) }, [visible, loaded, key])
  const block = pinBlock(report.revision, view, draft.x, draft.y)
  const update = (patch: Partial<NoteDraft>) => setDrafts((old) => ({ ...old, [key]: { ...(old[key] ?? { x: 500, y: 500, text: '' }), ...patch } }))
  const current = threads.filter((t) => { const pin = parsePin(t.block_id); return pin?.revision === report.revision && pin.id === view.id && pin.variant === view.variant.id })
  const previous = threads.filter((t) => parsePin(t.block_id)?.revision !== report.revision)
  const canPin = commentMode && view.status === 'ready' && !!view.expected && !!loaded[key] && !locked
  const send = async () => {
    if (!canPin || !draft.text.trim()) return
    onBusy(true)
    onError(null)
    const result = await transport.post('comment', { block_id: block, text: draft.text.trim(), ...(draft.thread ? { thread_id: draft.thread } : {}) })
    onBusy(false)
    if (result === 'ok') update({ text: '' })
    else onError('Comment was not accepted. Your note and target are retained; check the current version and retry.')
  }
  return <section aria-label="Frozen approval image">
    <p className="sb-muted">Frozen {view.state} · {view.variant.id} · {view.variant.theme} · version {report.revision}{commentMode ? '. Click the image to place a note, or use the coordinate controls.' : ''}</p>
    <div className="sb-pin-surface" style={{ maxWidth: view.variant.width }} onClick={(e) => { if (!canPin || e.target instanceof HTMLButtonElement) return; const rect = e.currentTarget.getBoundingClientRect(); update({ x: Math.round((e.clientX - rect.left) / rect.width * 1000), y: Math.round((e.clientY - rect.top) / rect.height * 1000), thread: undefined }) }}>
      <Capture key={`${report.revision}/${key}`} report={report} view={view} digest={view.expected} token={token} label={view.status === 'unverified' ? 'Prior image · read-only' : 'Approval image'} onResult={(ok) => { setLoaded((old) => ({ ...old, [key]: ok })) }} />
      {current.map((t, i) => { const pin = parsePin(t.block_id)!; return <button key={t.id} type="button" className="sb-pin" style={{ left: `${pin.x / 10}%`, top: `${pin.y / 10}%` }} aria-label={`Open note ${i + 1}: ${t.messages[0]?.text ?? t.id}`} disabled={!canPin} onClick={(e) => { e.stopPropagation(); update({ x: pin.x, y: pin.y, thread: t.id }) }}>{i + 1}</button> })}
      {canPin ? <span className="sb-pin sb-new-pin" aria-hidden="true" style={{ left: `${draft.x / 10}%`, top: `${draft.y / 10}%` }}>+</span> : null}
    </div>
    {commentMode ? <div className="sb-notes"><h3>Note target</h3><p className="sb-target">{block}</p><p>{view.screen} / {view.state} · {view.variant.id} · {view.variant.theme} · version {report.revision}</p>
      <div className="sb-coordinates">{(['x', 'y'] as const).map((axis) => <div key={axis}><label htmlFor={`${uid}-${axis}`}>{axis.toUpperCase()} (0–1000)</label><input id={`${uid}-${axis}`} type="range" min="0" max="1000" step="1" value={draft[axis]} disabled={!canPin} onChange={(e) => update({ [axis]: Number(e.target.value), thread: undefined })} /></div>)}</div>
      <label htmlFor={`${uid}-thread`}>Thread</label><select id={`${uid}-thread`} value={draft.thread ?? ''} disabled={!canPin} onChange={(e) => { const t = current.find((t) => t.id === e.target.value); const pin = t && parsePin(t.block_id); update({ thread: t?.id, ...(pin ? { x: pin.x, y: pin.y } : {}) }) }}><option value="">New note</option>{current.map((t, i) => <option key={t.id} value={t.id}>Thread {i + 1}{needsReply(t) ? ' · awaiting reply' : ' · replied'}</option>)}</select>
      <label htmlFor={`${uid}-note`}>Note</label><textarea id={`${uid}-note`} rows={3} maxLength={4000} value={draft.text} disabled={locked} onChange={(e) => update({ text: e.target.value })} /><button type="button" disabled={!canPin || !draft.text.trim()} onClick={() => void send()}>Post note</button>
      {current.length ? <ThreadList threads={current} /> : <p>No notes on this frozen view.</p>}
    </div> : current.length ? <ThreadList threads={current} /> : null}
    {previous.length ? <details className="sb-older"><summary>Earlier version notes ({previous.length}) · original targets retained</summary>{previous.map((t) => <section key={t.id}><p className="sb-target">{t.block_id}</p><ThreadList threads={[t]} /></section>)}</details> : null}
  </section>
}
