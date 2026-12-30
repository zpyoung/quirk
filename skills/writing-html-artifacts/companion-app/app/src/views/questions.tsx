import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type MouseEvent } from 'react'
import { AgentHtml, Diagram, blockKey } from '../blocks'
import type { AnswerState, Draft, Question, Step } from '../types'
import { stripRecommended } from '../format'
import { CommentField, FormError, StepFrame, SubmitButton, Tag, blockAttrs, useDraftSync, type ViewProps } from './common'

type QuestionsStep = Extract<Step, { kind: 'questions' }>

interface FormState {
  answers: Record<string, AnswerState>
  comment: string
}

/** The recommended option first, then the rest in authored order; never selected for the user. */
export function orderedOptions(question: Question) {
  const options = question.options ?? []
  if (!question.recommended) return options
  return [...options.filter((o) => o.id === question.recommended), ...options.filter((o) => o.id !== question.recommended)]
}

function restore(step: QuestionsStep, draft: Draft | null | undefined): FormState {
  const answers: Record<string, AnswerState> = {}
  for (const question of step.questions) {
    const saved = draft?.answers?.[question.id]
    if (saved && typeof saved === 'object') answers[question.id] = { ...saved }
  }
  return { answers, comment: typeof draft?.comment === 'string' ? draft.comment : '' }
}

function isAnswered(answer: AnswerState | undefined): boolean {
  if (!answer) return false
  if (answer.skipped) return true
  return Boolean(answer.selected?.length || answer.other?.trim() || answer.text?.trim())
}

/** Draft keeps typed values even on a skipped question; a submit sends a skip as just `skipped: true`. */
function serialize(step: QuestionsStep, state: FormState, forSubmit: boolean): Record<string, AnswerState> {
  const out: Record<string, AnswerState> = {}
  for (const question of step.questions) {
    const answer = state.answers[question.id]
    if (!answer) continue
    if (answer.skipped && forSubmit) {
      out[question.id] = { skipped: true }
      continue
    }
    const entry: AnswerState = {}
    if (question.type === 'text') {
      if (answer.text) entry.text = answer.text
    } else {
      if (answer.selected?.length) entry.selected = answer.selected
      if (answer.other) entry.other = answer.other
    }
    if (answer.skipped) entry.skipped = true
    if (Object.keys(entry).length) out[question.id] = entry
  }
  return out
}

function questionId(id: string) {
  return `round-question-${id}`
}

function jump(target: HTMLElement | null) {
  target?.scrollIntoView()
  target?.focus({ preventScroll: true })
}

const draftStatus = {
  saved: 'Draft saved',
  unsaved: 'Saving draft…',
  offline: 'Draft not saved. Retrying…',
  'too-large': 'Draft too large to save. Shorten an answer or comment.',
  interrupted: 'Draft not saved.',
}

interface QuestionsProps extends ViewProps<QuestionsStep> {
  resumedDraft?: Draft
  rememberDraft?(value: Draft, bases: () => readonly Draft[]): void
}

export function QuestionsView({ step, changed, draft, actions, resumedDraft, rememberDraft }: QuestionsProps) {
  const [state, setState] = useState<FormState>(() => restore(step, resumedDraft ?? draft))
  const [anchor, setAnchor] = useState((resumedDraft ?? draft)?.anchor)
  const [saved] = useState<Draft>(() => {
    const restored = restore(step, draft)
    return { answers: serialize(step, restored, false), comment: restored.comment, ...(draft?.anchor ? { anchor: draft.anchor } : {}) }
  })
  const initialAnchor = useRef(anchor)
  const round = useRef<HTMLDivElement>(null)
  const progress = useRef<HTMLDivElement>(null)
  const submitting = useRef(false)
  const [busy, setBusy] = useState(false)
  const [validate, setValidate] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [rejected, setRejected] = useState<FormState | null>(null)

  const topics = useMemo(() => {
    const groups = new Map<string, Question[]>()
    for (const question of step.questions) {
      const label = question.header || 'General'
      const group = groups.get(label)
      if (group) group.push(question)
      else groups.set(label, [question])
    }
    return [...groups]
  }, [step.questions])
  const missing = new Set<string>()
  let skipped = 0
  let seenAnchor = false
  let afterAnchor: string | undefined
  for (const [, questions] of topics) {
    for (const { id } of questions) {
      const answer = state.answers[id]
      if (answer?.skipped) skipped++
      else if (!isAnswered(answer)) {
        missing.add(id)
        if (seenAnchor && !afterAnchor) afterAnchor = id
      }
      if (id === anchor) seenAnchor = true
    }
  }
  const ready = step.questions.length
  const firstMissing = missing.values().next().value
  const nextUnanswered = afterAnchor ?? firstMissing

  const draftAnswers = useMemo(() => serialize(step, state, false), [step.questions, state.answers])
  const draftValue = useMemo<Draft>(
    () => ({ answers: draftAnswers, comment: state.comment, ...(anchor ? { anchor } : {}) }),
    [draftAnswers, state.comment, anchor],
  )
  const saveStatus = useDraftSync(step.id, draftValue, actions, saved, rememberDraft)

  useEffect(() => {
    const root = round.current
    if (!root) return
    const cards = root.querySelectorAll<HTMLElement>('[data-round-question]')
    const progressBar = progress.current
    const measure = () => root.style.setProperty('--round-offset', `${(progressBar?.offsetHeight ?? 0) + 12}px`)
    const observer = new ResizeObserver(measure)
    if (progressBar) observer.observe(progressBar)
    measure()
    if (initialAnchor.current) document.getElementById(questionId(initialAnchor.current))?.scrollIntoView()
    let frame = 0
    const onScroll = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        const bounds = root.getBoundingClientRect()
        const edge = Math.max(0, progress.current?.getBoundingClientRect().bottom ?? 0) + 12
        if (bounds.top > edge || bounds.bottom <= edge) return
        let low = 0
        let high = cards.length
        while (low < high) {
          const mid = (low + high) >>> 1
          if (cards[mid].getBoundingClientRect().bottom <= edge) low = mid + 1
          else high = mid
        }
        const topCard = cards[low]
        if (topCard && topCard.getBoundingClientRect().top < window.innerHeight) setAnchor(topCard.dataset.roundQuestion)
      })
    }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      observer.disconnect()
      cancelAnimationFrame(frame)
    }
  }, [])

  const goToQuestion = (id: string, input = false) => {
    const card = document.getElementById(questionId(id))
    setAnchor(id)
    const answer = input ? card?.querySelector<HTMLElement>('[data-answer]') : null
    jump(answer || card)
  }

  const follow = (event: MouseEvent<HTMLAnchorElement>, callback: () => void) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    callback()
  }

  const patch = (qid: string, next: Partial<AnswerState> | ((a: AnswerState) => AnswerState)) =>
    setState((s) => {
      const current = s.answers[qid] ?? {}
      const updated = typeof next === 'function' ? next(current) : { ...current, ...next }
      return { ...s, answers: { ...s.answers, [qid]: updated } }
    })

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault()
    if (submitting.current || rejected === state) return
    setError(null)
    if (firstMissing) {
      setValidate(true)
      // The input's error description must be present before assistive tech reads the newly focused input.
      requestAnimationFrame(() => goToQuestion(firstMissing, true))
      return
    }
    submitting.current = true
    setBusy(true)
    const payload: Record<string, unknown> = { answers: serialize(step, state, true) }
    if (state.comment.trim()) payload.comment = state.comment
    const result = await actions.submit(payload)
    if (result === 'error' || result === 'too-large') {
      submitting.current = false
      setBusy(false)
      if (result === 'too-large') setRejected(state)
      else setError('Could not send your answers. Check the connection and try again.')
    }
  }

  return (
    <StepFrame step={step} changed={changed}>
      <div className="question-form">
        <div id="round-progress" ref={progress} className="round-progress" tabIndex={-1} data-current-question={anchor}>
          <div className="round-progress-row">
            <p className="round-tally" aria-label="Round progress" role="status">
              <strong>{ready} ready</strong><span>{ready - skipped - missing.size} answered</span>
              <span>{skipped} skipped</span><span>{missing.size} unanswered</span>
            </p>
            <button type="button" className="link-button" disabled={!nextUnanswered} onClick={() => {
              if (nextUnanswered) goToQuestion(nextUnanswered, true)
            }}>Next unanswered</button>
          </div>
          <nav className="round-topics" aria-label="Round topics">
            {topics.map(([label], i) => (
              <a key={label} href={`#round-topic-${i + 1}`}
                onClick={(event) => follow(event, () => jump(document.getElementById(`round-topic-${i + 1}`)))}>
                {i + 1}. {label}
              </a>
            ))}
          </nav>
          <div className="round-progress-row">
            <p className="draft-status" data-state={saveStatus} role="status">{draftStatus[saveStatus]}</p>
            <a className="round-mobile-link" href="#session-panel">Chat and decisions</a>
          </div>
        </div>
        <div className="round-questions" ref={round}>
          {topics.map(([label, questions], i) => (
            <section className="round-topic" key={label} aria-labelledby={`round-topic-${i + 1}`}>
              <h2 id={`round-topic-${i + 1}`} tabIndex={-1}>{i + 1}. {label}</h2>
              {questions.map((question) => (
                <QuestionBlock
                  key={question.id}
                  stepId={step.id}
                  question={question}
                  answer={state.answers[question.id]}
                  invalid={validate && missing.has(question.id)}
                  changed={changed}
                  patch={(next) => patch(question.id, next)}
                />
              ))}
            </section>
          ))}
        </div>
        <CommentField value={state.comment} onChange={(comment) => setState((s) => ({ ...s, comment }))} label="Comment on this batch (optional)" />
        {validate && missing.size ? (
          <div className="round-errors">
            <p className="form-error" role="alert">Answer or skip {missing.size === 1 ? 'the remaining question' : `the ${missing.size} remaining questions`}.</p>
            <ul>
              {topics.flatMap(([, questions]) => questions.filter((q) => missing.has(q.id)).map((q) => (
                <li key={q.id}><a href={`#${questionId(q.id)}`} onClick={(event) => follow(event, () => goToQuestion(q.id, true))}>{q.prompt}</a></li>
              )))}
            </ul>
          </div>
        ) : null}
        <FormError message={rejected === state ? 'Answers are too large to submit. Shorten an answer or comment, then try again.' : error} />
        {/* Experiment controls never share a form with Submit, even if their markup uses a default submit button. */}
        <form className="actions" onSubmit={onSubmit}>
          <SubmitButton label="Submit answers" busy={busy} disabled={rejected === state} />
        </form>
      </div>
    </StepFrame>
  )
}

interface QuestionBlockProps {
  stepId: string
  question: Question
  answer: AnswerState | undefined
  invalid: boolean
  changed: Set<string>
  patch(next: Partial<AnswerState> | ((a: AnswerState) => AnswerState)): void
}

function QuestionBlock({ stepId, question, answer, invalid, changed, patch }: QuestionBlockProps) {
  const uid = useId()
  const skipped = Boolean(answer?.skipped)
  const selected = answer?.selected ?? []
  const options = orderedOptions(question)
  const hasPreviews = options.some((option) => option.preview_html)
  const name = `${uid}-${question.id}`
  const errorId = `${name}-error`
  const inputAttrs = { disabled: skipped, 'aria-invalid': invalid || undefined, 'aria-describedby': invalid ? errorId : undefined }

  const toggle = (oid: string) =>
    patch((a) => {
      const current = a.selected ?? []
      if (question.type === 'single') return { ...a, selected: [oid], other: '' }
      return { ...a, selected: current.includes(oid) ? current.filter((id) => id !== oid) : [...current, oid] }
    })

  return (
    <div className="question" id={questionId(question.id)} tabIndex={-1} role="group" aria-labelledby={`${name}-prompt`}
      data-round-question={question.id} data-skipped={skipped || undefined} {...blockAttrs(`question:${question.id}`, changed)}>
      <fieldset>
      <legend className="question-prompt" id={`${name}-prompt`}>{question.prompt}</legend>
      {question.context ? <p className="question-context">{question.context}</p> : null}
      {question.why ? <p className="question-why"><strong>Why it matters:</strong> {question.why}</p> : null}
      {invalid ? <p id={errorId} className="form-error">Enter an answer or skip this question.</p> : null}
      <AgentHtml key={blockKey(stepId, `content:${question.id}`)} html={question.content_html} />
      {question.diagram ? <Diagram key={blockKey(stepId, `diagram:${question.id}`)} source={question.diagram} /> : null}
      {hasPreviews || question.content_html ? <p className="experiment-note">Explore the preview without choosing an answer.</p> : null}
      {question.type === 'text' ? (
        <div className="field">
          <label htmlFor={`${name}-text`}>Your answer</label>
          <textarea id={`${name}-text`} rows={3} value={answer?.text ?? ''} onChange={(e) => patch({ text: e.target.value })} data-answer {...inputAttrs} />
        </div>
      ) : (
        <>
          <div className="options" data-visual={hasPreviews || undefined}>
            {options.map((option) => {
              const inputId = `${name}-${option.id}`
              const recommended = option.id === question.recommended
              return (
                <div key={option.id} className="option-card" {...blockAttrs(`option:${question.id}/${option.id}`, changed)}>
                  <label htmlFor={inputId} className="option-pick">
                    <input
                      id={inputId}
                      type={question.type === 'single' ? 'radio' : 'checkbox'}
                      name={name}
                      value={option.id}
                      checked={selected.includes(option.id)}
                      onChange={() => toggle(option.id)}
                      data-answer
                      {...inputAttrs}
                    />
                    <span className="option-text">
                      <span className="option-label">
                        {stripRecommended(option.label)}
                        {recommended ? <>{' '}<Tag>(Recommended)</Tag></> : null}
                      </span>
                      {option.description ? <span className="option-description">{option.description}</span> : null}
                    </span>
                  </label>
                  <AgentHtml key={blockKey(stepId, `preview:${question.id}/${option.id}`)} html={option.preview_html} className="option-preview" />
                </div>
              )
            })}
          </div>
          <div className="field other-field">
            <label htmlFor={`${name}-other`}>Other</label>
            <input
              id={`${name}-other`}
              type="text"
              value={answer?.other ?? ''}
              data-answer
              {...inputAttrs}
              onChange={(e) =>
                patch((a) => ({ ...a, other: e.target.value, selected: question.type === 'single' && e.target.value ? [] : a.selected }))
              }
            />
          </div>
        </>
      )}
      </fieldset>
      <div className="question-tools">
        <button
          type="button"
          className="link-button"
          aria-pressed={skipped}
          onClick={() => patch((a) => ({ ...a, skipped: a.skipped ? undefined : true }))}
        >
          {skipped ? 'Undo skip' : 'Skip'}
        </button>
      </div>
    </div>
  )
}
