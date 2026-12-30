import { useLayoutEffect, useState } from 'react'
import { KitProvider } from '../blocks'
import type { Actions, Snapshot, Step } from '../types'
import { ApproachesView } from './approaches'
import type { ViewProps } from './common'
import { DesignView } from './design'
import { DoneView } from './done'
import { createRoundDrafts } from './draft'
import { EditCardView } from './edit-card'
import { HandOffView } from './hand-off'
import { MockReviewView } from './mock-review'
import { QuestionsView } from './questions'
import { SpecReviewView } from './spec'
import { StorybookView } from './storybook'
import { WaitingView } from './waiting'

/** Every agent HTML field of a step, so the kit libraries it needs load before any of it mounts. */
export function stepHtml(step: Step): string[] {
  const parts: string[] = [step.intro_html ?? '']
  switch (step.kind) {
    case 'questions':
      for (const q of step.questions) {
        parts.push(q.content_html ?? '')
        for (const o of q.options ?? []) parts.push(o.preview_html ?? '')
      }
      break
    case 'approaches':
      for (const a of step.approaches) parts.push(a.content_html ?? '')
      break
    case 'design-section':
      for (const s of step.sections) parts.push(s.body_html ?? '')
      break
    default:
      break
  }
  return parts
}

function renderStep(step: Exclude<Step, { kind: 'questions' }>, props: Omit<ViewProps, 'step'>) {
  switch (step.kind) {
    case 'approaches':
      return <ApproachesView key={step.id} step={step} {...props} />
    case 'storybook-review':
      return <StorybookView key={`${step.id}/${step.revision}/${step.nonce}`} step={step} {...props} />
    case 'mock-review':
      return <MockReviewView key={step.id} step={step} {...props} />
    case 'design-section':
      return <DesignView key={step.id} step={step} {...props} />
    case 'spec-review':
      return <SpecReviewView key={step.id} step={step} {...props} />
    case 'edit-card':
      return <EditCardView key={step.id} step={step} {...props} />
    case 'hand-off':
      return <HandOffView key={step.id} step={step} {...props} />
    case 'done':
      return <DoneView key={step.id} step={step} {...props} />
  }
}

export interface StepAreaProps {
  snapshot: Snapshot
  token: string
  actions: Actions
  /** Step id the user has just submitted; the view shows waiting for it before the server confirms. */
  submittedStepId?: string | null
}

/** The main area: the waiting view when the step is null or submitted, otherwise the view for the step's kind. */
export function StepArea({ snapshot, token, actions, submittedStepId }: StepAreaProps) {
  const { step, resume, draft } = snapshot
  const waiting = !step || snapshot.step_state === 'submitted' || submittedStepId === step.id
  const [roundDrafts] = useState(createRoundDrafts)
  useLayoutEffect(() => {
    if (step && waiting) roundDrafts.forget(step.id)
    if (resume) roundDrafts.forget(resume.from_step)
  }, [roundDrafts, step?.id, waiting, resume])
  if (!step || waiting) return <WaitingView status={snapshot.status} actions={actions} />
  const changed = new Set(step.changed?.blocks ?? [])
  const props = { changed, draft, actions, token, threads: snapshot.threads }
  if (step.kind === 'questions') {
    const resumedDraft = resume ? roundDrafts.resume(resume, step.questions, draft ?? {}) : undefined
    return (
      <KitProvider htmlParts={stepHtml(step)}>
        <QuestionsView key={step.id} step={step} {...props} resumedDraft={resumedDraft}
          rememberDraft={(value, bases) => roundDrafts.remember(step.id, { questions: step.questions, value, bases })} />
      </KitProvider>
    )
  }
  return <KitProvider htmlParts={stepHtml(step)}>{renderStep(step, props)}</KitProvider>
}
