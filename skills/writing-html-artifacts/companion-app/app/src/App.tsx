import { useEffect, useMemo, useRef, useState } from 'react'
import './views/storybook.css'
import { reviewDuringRun } from './views/storybook-model'
import { Theme } from '@astryxdesign/core/theme'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'
import { readBoot } from './boot'
import { useReadySignal } from './notify'
import { DiffPage } from './run/diff-page'
import { FindingsPage } from './run/findings-page'
import { pickPage } from './run/format'
import { RunPage } from './run/run-view'
import { Connecting, NotConnected, ShellView } from './shell'
import { nextThemeMode, setThemeMode, useThemeMode } from './theme'
import { postEvent, useSnapshotFeed } from './transport'
import type { Actions, PostResult, StageId } from './types'

function ThemeToggle() {
  const mode = useThemeMode()
  return (
    <button type="button" className="link-button theme-toggle" onClick={() => setThemeMode(nextThemeMode(mode))}>
      Theme: {mode}
    </button>
  )
}

export { pickPage }

export default function App() {
  const mode = useThemeMode()
  const boot = useMemo(readBoot, [])
  const search = location.search
  const feed = useSnapshotFeed(boot !== null && pickPage(search, false) !== 'diff')
  const run = feed.snapshot?.run ?? null
  const page = pickPage(search, run !== null)
  const [submittedStepId, setSubmittedStepId] = useState<string | null>(null)
  const [openStage, setOpenStage] = useState<StageId | null>(null)
  const step = feed.snapshot?.step ?? null
  const stepRef = useRef(step)
  stepRef.current = step
  const refresh = feed.refresh

  useReadySignal(step?.id ?? null)

  useEffect(() => {
    setSubmittedStepId(null)
    setOpenStage(null)
  }, [step?.id, step?.nonce])

  const actions = useMemo<Actions>(() => {
    const finish = <R extends PostResult,>(result: R, optimisticStep: string | null): R => {
      if (result === 'ok' && optimisticStep) setSubmittedStepId(optimisticStep)
      if (result === 'superseded') setSubmittedStepId(null)
      if (result === 'ok' || result === 'superseded') refresh()
      return result
    }
    return {
      async submit(payload) {
        const current = stepRef.current
        if (!boot || !current) return 'error'
        const result = await postEvent(boot, 'submit', payload, { nonce: current.nonce })
        return finish(result === 'too-large' && current.kind !== 'questions' ? 'error' : result, current.id)
      },
      async send(type, payload, withNonce) {
        if (!boot) return 'error'
        const current = stepRef.current
        const nonce = withNonce ? current?.nonce : undefined
        const result = await postEvent(boot, type, payload, { nonce })
        return finish(result === 'too-large' ? 'error' : result, type === 'edit-decision' && current ? current.id : null)
      },
      async saveDraft(stepId, payload) {
        if (!boot) return 'error'
        const result = await postEvent(boot, 'draft', payload, { step: stepId })
        if (result === 'superseded') refresh()
        return result
      },
    }
  }, [boot, refresh])

  const themeMode = mode === 'auto' ? 'system' : mode
  let body
  if (page === 'diff') {
    body = <DiffPage task={new URLSearchParams(search).get('task') ?? ''} />
  } else if (page === 'findings') {
    body = <FindingsPage run={run} round={new URLSearchParams(search).get('round') ?? ''} />
  } else if (!boot) body = <NotConnected />
  else if (!feed.snapshot) body = <Connecting paused={feed.paused} />
  else if (page === 'run' && !reviewDuringRun(search, step, feed.snapshot.step_state, submittedStepId)) {
    body = <RunPage snapshot={feed.snapshot} boot={boot} paused={feed.paused} headerExtras={<ThemeToggle />} />
  } else {
    body = (
      <ShellView
        snapshot={feed.snapshot}
        token={boot.token}
        actions={actions}
        paused={feed.paused}
        submittedStepId={submittedStepId}
        openStage={openStage}
        onOpenStage={setOpenStage}
        headerExtras={<ThemeToggle />}
      />
    )
  }
  return <Theme theme={neutralTheme} mode={themeMode}>{body}</Theme>
}
