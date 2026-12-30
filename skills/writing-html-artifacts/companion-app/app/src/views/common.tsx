import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Button } from '@astryxdesign/core/Button'
import { AgentHtml, Md, blockKey } from '../blocks'
import type { Actions, Draft, Step, Thread } from '../types'
import { onTransportRecovered } from '../transport'
import { createDraftGate, retryDelay } from './draft'

export interface ViewProps<S extends Step = Step> {
  step: S
  changed: Set<string>
  draft: Draft | null | undefined
  actions: Actions
  token: string
  threads?: Thread[]
}

/** Attributes for a commentable block: its stable id, plus a marker when the latest revision changed it. */
export function blockAttrs(id: string, changed: Set<string>): { 'data-block-id': string; 'data-changed'?: 'true' } {
  return changed.has(id) ? { 'data-block-id': id, 'data-changed': 'true' } : { 'data-block-id': id }
}

export function StepFrame({ step, changed, children }: { step: Step; changed: Set<string>; children: ReactNode }) {
  return (
    <article className="step" data-step-kind={step.kind} data-step-id={step.id}>
      <header className="step-head">
        <h1 className="step-title">{step.title}</h1>
        {step.changed?.summary ? (
          <p className="changed-banner">
            <strong>What changed:</strong> {step.changed.summary}
          </p>
        ) : null}
        <Md source={step.intro_md} className="step-intro" />
        <AgentHtml key={blockKey(step.id, 'intro_html')} html={step.intro_html} className="step-intro" />
      </header>
      <div data-changed-count={changed.size || undefined}>{children}</div>
    </article>
  )
}

/**
 * Debounces draft saves and waits for each POST before scheduling the latest value. An explicit `initial`
 * is the server's baseline when the form started with local edits carried over from an interrupted step.
 * Failed saves are retried with a growing wait, reset when the snapshot feed recovers.
 */
export function useDraftSync(
  stepId: string, value: Draft, actions: Actions, initial?: Draft,
  remember?: (value: Draft, bases: () => readonly Draft[]) => void,
): 'saved' | 'unsaved' | 'offline' | 'too-large' | 'interrupted' {
  const [gate] = useState(createDraftGate)
  const failures = useRef(0)
  const [attempt, setAttempt] = useState(0)
  const pending = gate.wants(stepId, value, initial)

  useLayoutEffect(() => {
    remember?.(value, () => gate.bases(stepId, value))
  })

  useEffect(
    () =>
      onTransportRecovered(() => {
        failures.current = 0
        setAttempt((n) => n + 1)
      }),
    [],
  )

  useLayoutEffect(() => {
    if (!pending) {
      failures.current = 0
      return undefined
    }
    if (gate.saving(stepId)) return undefined
    const wait = failures.current === 0 ? 500 : retryDelay(failures.current)
    const timer = setTimeout(() => {
      void gate.save(stepId, value, (id, draft) => actions.saveDraft(id, draft as Record<string, unknown>)).then((result) => {
        failures.current = result === 'error' ? failures.current + 1 : 0
        // re-evaluate against what the server now holds: an edit made while this save was in flight may differ from it
        setAttempt((n) => n + 1)
      })
    }, wait)
    return () => clearTimeout(timer)
  }, [stepId, value, actions, attempt, gate, pending])
  if (gate.rejected(stepId, value)) return 'too-large'
  if (!pending && gate.bases(stepId, value).length) return 'interrupted'
  return pending ? (failures.current ? 'offline' : 'unsaved') : 'saved'
}

export function CommentField({ value, onChange, label = 'Comment (optional)' }: { value: string; onChange(next: string): void; label?: string }) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea id={id} rows={3} value={value} onChange={(event) => onChange(event.target.value)} />
    </div>
  )
}

export function FormError({ message }: { message: string | null }) {
  return (
    <p className="form-error" role="alert" hidden={!message}>
      {message}
    </p>
  )
}

export function SubmitButton({ label, busy, disabled }: { label: string; busy: boolean; disabled?: boolean }) {
  return <Button type="submit" variant="primary" label={label} isDisabled={busy || disabled} />
}

export function Tag({ children, tone = 'accent' }: { children: ReactNode; tone?: 'accent' | 'muted' | 'warn' }) {
  return <span className={`tag tag-${tone}`}>{children}</span>
}
