import type { AnswerState, Draft, PostResult, Question, RoundResume } from '../types'

function canonical(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonical)
  if (value && typeof value === 'object') {
    return Object.fromEntries(
      Object.entries(value as Record<string, unknown>)
        .filter(([, v]) => v !== undefined)
        .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
        .map(([k, v]) => [k, canonical(v)]),
    )
  }
  return value
}

/** The draft's content as a string that is equal exactly when the content is equal, whatever the object identity or key order. */
export function draftKey(value: Draft): string {
  return JSON.stringify(canonical(value))
}

export interface DraftGate {
  /**
   * Whether `value` still needs saving for `stepId`. Unless provided, the first value is the server baseline.
   * An outstanding POST keeps the status pending even if the form returns to its last saved value.
   */
  wants(stepId: string, value: Draft, initial?: Draft): boolean
  rejected(stepId: string, value: Draft): boolean
  saving(stepId: string): boolean
  bases(stepId: string, value: Draft): readonly Draft[]
  /**
   * Saves `value` through `post` and updates the baseline only when the server takes it (`ok`). A
   * `superseded` response stops retries without forgetting the local edit. An `error` leaves the draft pending, so
   * `wants` stays true for it until a later save succeeds.
   *
   * Saves for one step never overlap: while one is in flight a newer `save` only replaces the single pending
   * value, which is posted once the in-flight one settles and only if it still differs from what the server
   * last took. Every caller waiting on a step resolves with the result of the last post made for it.
   */
  save(stepId: string, value: Draft, post: DraftPost): Promise<PostResult>
}

type DraftPost = (stepId: string, value: Draft) => Promise<PostResult>

interface Pending {
  value: Draft
  post: DraftPost
  waiters: ((result: PostResult) => void)[]
}

type Flight = { active: Draft; pending: Pending | null }

function sameSelection(a: string[] | undefined, b: string[] | undefined) {
  return a === b || Boolean(a && b && a.length === b.length && a.every((id, i) => id === b[i]))
}

function sameContent(a: Draft, b: Draft) {
  if (a.comment !== b.comment || a.pick !== b.pick) return false
  if (a.answers === b.answers) return true
  if (!a.answers || !b.answers || Object.keys(a.answers).length !== Object.keys(b.answers).length) return false
  for (const id of Object.keys(a.answers)) {
    const left = a.answers[id]
    const right = b.answers[id]
    if (!right || left.text !== right.text || left.other !== right.other || left.skipped !== right.skipped ||
        !sameSelection(left.selected, right.selected)) return false
  }
  return true
}

function sameDraft(a: Draft, b: Draft) {
  return a.anchor === b.anchor && sameContent(a, b)
}

export function createDraftGate(): DraftGate {
  let stepId: string | null = null
  let last: Draft = {}
  let oversized: Draft | null = null
  // A failed response can hide a committed write. Correct it even when returning to `last`.
  let unconfirmed: Draft | null = null
  let superseded = false
  const inFlight = new Map<string, Flight>()

  async function drain(id: string, flight: Flight, first: { value: Draft; post: DraftPost }): Promise<PostResult> {
    const waiters: ((result: PostResult) => void)[] = []
    let result: PostResult = 'error'
    try {
      let current = first
      for (;;) {
        flight.active = current.value
        result = await current.post(id, current.value)
        if (id === stepId) {
          if (result === 'too-large') oversized = current.value
          if ((result === 'error' || result === 'superseded') && (!unconfirmed || !sameDraft(last, current.value))) {
            unconfirmed = current.value
          }
          if (result === 'superseded') superseded = true
          if (result === 'ok') {
            last = current.value
            oversized = null
            unconfirmed = null
          }
        }
        const next = flight.pending
        flight.pending = null
        if (!next) break
        waiters.push(...next.waiters)
        if (result === 'superseded' || id !== stepId) break
        const settled = !unconfirmed && sameDraft(last, next.value)
        if (settled || (oversized && sameContent(oversized, next.value))) {
          result = settled ? 'ok' : 'too-large'
          break
        }
        current = next
      }
      return result
    } finally {
      inFlight.delete(id)
      const rest = flight.pending as Pending | null
      if (rest) waiters.push(...rest.waiters)
      for (const resolve of waiters) resolve(result)
    }
  }

  return {
    wants(id, value, initial = value) {
      if (id !== stepId) {
        stepId = id
        last = initial
        oversized = null
        unconfirmed = null
        superseded = false
      }
      return !superseded && !(oversized && sameContent(oversized, value)) &&
        (inFlight.has(id) || unconfirmed !== null || !sameDraft(last, value))
    },
    rejected(id, value) {
      return id === stepId && oversized !== null && sameContent(oversized, value)
    },
    saving(id) {
      return inFlight.has(id)
    },
    bases(id, value) {
      if (id !== stepId) return []
      const active = inFlight.get(id)?.active
      if (active && unconfirmed) return [last, active, unconfirmed]
      const unsettled = active ?? unconfirmed
      if (unsettled) return [last, unsettled]
      return sameDraft(last, value) ? [] : [last]
    },
    save(id, value, post) {
      const flight = inFlight.get(id)
      if (!flight) {
        const started: Flight = { active: value, pending: null }
        inFlight.set(id, started)
        return drain(id, started, { value, post })
      }
      return new Promise<PostResult>((resolve) => {
        const waiters = flight.pending ? [...flight.pending.waiters, resolve] : [resolve]
        flight.pending = { value, post, waiters }
      })
    },
  }
}

interface PendingRound {
  questions: readonly Question[]
  value: Draft
  bases(): readonly Draft[]
}

function sameShape(a: Question, b: Question) {
  return a.type === b.type && (a.options?.length ?? 0) === (b.options?.length ?? 0) &&
    (a.options ?? []).every(({ id }) => b.options?.some((option) => option.id === id))
}

/** Holds unsaved question edits only in this tab, until the server names the source of a resumed round. */
export function createRoundDrafts() {
  const rounds = new Map<string, PendingRound>()
  return {
    remember(id: string, pending: PendingRound) {
      if (pending.bases().length) rounds.set(id, pending)
      else rounds.delete(id)
    },
    forget(id: string) {
      rounds.delete(id)
    },
    resume(resume: RoundResume, questions: readonly Question[], saved: Draft): Draft {
      const pending = rounds.get(resume.from_step)
      if (!pending) return saved
      const bases = pending.bases()
      if (!bases.length) return saved

      const old = new Map(pending.questions.map((q) => [q.id, q]))
      const discarded = new Set(resume.discarded)
      const value = pending.value
      const answers = { ...saved.answers }
      for (const question of questions) {
        const id = question.id
        const prior = old.get(id)
        if (!prior || discarded.has(id) || !sameShape(prior, question)) continue
        const answer = value.answers?.[id]
        const priorAnswers = bases.map((base) => base.answers?.[id])
        const server = answers[id]
        const merged: AnswerState = {}
        const skipped = priorAnswers.some((base) => base?.skipped !== answer?.skipped) ? answer?.skipped : server?.skipped
        if (skipped) merged.skipped = skipped
        if (question.type === 'text') {
          const text = priorAnswers.some((base) => base?.text !== answer?.text) ? answer?.text : server?.text
          if (text) merged.text = text
        } else {
          // A selection and Other are one field: either may clear the other in a single-choice question.
          const choice = priorAnswers.some((base) => base?.other !== answer?.other ||
            !sameSelection(base?.selected, answer?.selected)) ? answer : server
          if (choice?.other) merged.other = choice.other
          if (choice?.selected?.length) merged.selected = choice.selected
        }
        if (Object.keys(merged).length) answers[id] = merged
        else delete answers[id]
      }
      const comment = bases.some((base) => base.comment !== value.comment) ? value.comment : saved.comment
      const anchor = value.anchor && questions.some((q) => q.id === value.anchor) &&
        bases.some((base) => base.anchor !== value.anchor) ? value.anchor : saved.anchor
      return { answers, comment, anchor }
    },
  }
}

const RETRY_BASE_MS = 1000
const RETRY_CAP_MS = 16_000

/** Wait before retrying a draft save after `failures` consecutive failures (1-based): 1 s doubling to a 16 s cap. */
export function retryDelay(failures: number): number {
  return Math.min(RETRY_CAP_MS, RETRY_BASE_MS * 2 ** Math.max(0, failures - 1))
}

/** The pick saved in `draft`, only when it names one of `ids`; otherwise nothing is selected. */
export function restorePick(draft: Draft | null | undefined, ids: readonly string[]): string {
  const pick = draft?.pick
  return typeof pick === 'string' && ids.includes(pick) ? pick : ''
}

/** The draft for a view with one pick and a comment; an empty pick is left out. */
export function pickDraft(pick: string, comment: string): Draft {
  return pick ? { answers: {}, comment, pick } : { answers: {}, comment }
}
