import { ArrowCounterClockwiseIcon, ArrowRightIcon } from '@phosphor-icons/react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { useId, useLayoutEffect, useReducer, useRef, useState, type Dispatch } from 'react'
import { Link } from 'react-router'
import { queryKeys } from '../../api/queryKeys.ts'
import { useApi } from '../../api/useApi.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { SCENARIO_TYPES, type Scenario, type ScenarioType, type Verdict } from '../../api/types.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { panelId, tabId } from '../../scenario/channelIds.ts'
import { ChannelTabs } from '../../scenario/ChannelTabs.tsx'
import { CHANNEL_PLURALS } from '../../scenario/labels.ts'
import { claimArrival, claimFocus, handOffFocus, type FocusClaim } from '../../components/focusHandoff.ts'
import { resultInReadingOrder } from '../../scenario/readingOrder.ts'
import { ResultPanel } from '../../scenario/ResultPanel.tsx'
import { ScenarioSkeleton } from '../../scenario/ScenarioSkeleton.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { VerdictButtons } from '../../scenario/VerdictButtons.tsx'
import { signUpPath, useSignupMode } from '../../site/signupMode.ts'
import { demo } from '../landing/content.ts'
import { waitlistEntry } from '../waitlist/content.ts'
import { demoReducer, initialDemoState, score, type ChannelProgress, type DemoAction } from './demoProgress.ts'

const LOAD_ERRORS: ErrorCopy = {
  status: { 429: 'The demo is busy right now. Wait a minute, then try again.' },
  fallback: 'The scenarios did not load. Try again in a moment.',
}

const GRADE_ERRORS: ErrorCopy = {
  status: {
    404: 'This scenario is no longer available. Reload the page to get the current set.',
    429: 'The demo is busy right now. Wait a minute, then answer again.',
  },
  fallback: 'Your answer was not graded. Try again.',
}

/** The channel's scenarios; the panel and the progress row above it share this one cached query. */
function useChannelScenarios(channel: ScenarioType) {
  const api = useApi()
  return useQuery({
    queryKey: queryKeys.demoScenarios(channel),
    queryFn: () => api.listDemoScenarios(channel),
    staleTime: Infinity,
  })
}

function StepMeter({ progress, scenarios }: { progress: ChannelProgress; scenarios: readonly Scenario[] }) {
  const total = scenarios.length
  return (
    <div className="flex min-w-48 flex-1 items-center gap-3">
      <p className="caption-1 shrink-0 text-ink-muted">
        Scenario {Math.min(progress.index + 1, total)} of {total}
      </p>
      <ol aria-hidden className="flex flex-1 gap-1">
        {scenarios.map((scenario, index) => {
          const result = progress.results[scenario.id]
          const tone = result ? (result.correct ? 'bg-success' : 'bg-danger') : index === progress.index ? 'bg-ink-muted' : 'bg-surface-3'
          return <li key={scenario.id} className={`h-1 flex-1 rounded-full transition-colors duration-500 ease-base ${tone}`} />
        })}
      </ol>
    </div>
  )
}

function Finished({
  channel,
  progress,
  total,
  onRestart,
  onSwitch,
}: {
  channel: ScenarioType
  progress: ChannelProgress
  total: number
  onRestart: () => void
  onSwitch: (type: ScenarioType) => void
}) {
  const { state } = useAuth()
  const mode = useSignupMode()
  // A signed in learner already has an account, so the waitlist is only for visitors.
  const waitlist = mode === 'waitlist' && state.status !== 'signed-in'
  const others = SCENARIO_TYPES.filter((type) => type !== channel)
  return (
    <div className="enter flex flex-col gap-6 rounded-2xl bg-surface-2 p-6 sm:p-8">
      <div className="flex flex-col gap-2">
        <h3 className="heading-4" tabIndex={-1}>
          You spotted {score(progress)} of {total} {CHANNEL_PLURALS[channel]}
        </h3>
        <p className="body-3 text-ink-muted">
          {waitlist
            ? waitlistEntry.demoBody
            : 'Real scams adapt to what works on you. An account gives you new scenarios aimed at the warning signs you missed, and harder ones as you improve.'}
        </p>
      </div>
      {state.status === 'unavailable' ? (
        <p className="body-5">Sign in is not available right now, so adaptive training is switched off on this site.</p>
      ) : (
        <div>
          <Link to={state.status === 'signed-in' ? '/app' : signUpPath(mode)} className="btn btn-primary">
            {state.status === 'signed-in' ? 'Continue training' : waitlist ? waitlistEntry.demoCta : 'Create a free account'}
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        </div>
      )}
      <div className="flex flex-wrap gap-3">
        {others.map((type) => (
          <button
            key={type}
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              onSwitch(type)
            }}
          >
            Try {CHANNEL_PLURALS[type]}
          </button>
        ))}
        <button type="button" className="btn btn-ghost btn-sm" onClick={onRestart}>
          <ArrowCounterClockwiseIcon aria-hidden size={16} weight="bold" />
          Start over
        </button>
      </div>
    </div>
  )
}

/** One answer on its way: `round` is only read when the result is back. */
type Judged = { scenario: Scenario; verdict: Verdict; round: number }

function ChannelPanel({
  channel,
  progress,
  dispatch,
  onSwitch,
}: {
  channel: ScenarioType
  progress: ChannelProgress
  dispatch: Dispatch<DemoAction>
  onSwitch: (type: ScenarioType) => void
}) {
  const api = useApi()
  const scenarios = useChannelScenarios(channel)
  const grade = useMutation({
    mutationFn: ({ scenario, verdict }: Judged) =>
      api.submitDemoAttempt(scenario.id, verdict),
    // The panel can be gone (another channel) or on another scenario by now: the answer carries what it graded.
    onSuccess: (result, { scenario, round }) => {
      dispatch({ type: 'answered', channel, scenarioId: scenario.id, round, result })
    },
  })
  // The call whose recording failed to load, so it shows a plain message instead of a dead player.
  const [failedAudio, setFailedAudio] = useState<string | null>(null)
  /** When the answer on screen was pressed, so its outcome takes focus only while that answer is the newest action (ResultPanel). */
  const [answered, setAnswered] = useState<{ scenarioId: string; round: number; claim: FocusClaim } | null>(null)
  /** What led to the scenario on screen: this panel arriving (its channel chosen; it is keyed by channel), or Next. For an outcome shown with no press of its answer. */
  const [shownBy, setShownBy] = useState<FocusClaim>(claimArrival)
  /** What a press of Next, See your score or Start over led to. The button is gone by then, so focus goes to the new screen's heading, as in a signed in round. */
  const screen = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (shownBy.kind !== 'press') return
    const heading = screen.current?.querySelector<HTMLElement>('h3')
    if (!heading) return
    if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
    handOffFocus(heading, shownBy)
  }, [shownBy])

  if (scenarios.isPending) return <ScenarioSkeleton label="Loading scenarios" />
  if (scenarios.isError) {
    return (
      <ErrorMessage
        error={describeError(scenarios.error, LOAD_ERRORS)}
        action={
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={scenarios.isFetching}
            aria-busy={scenarios.isFetching}
            onClick={() => void scenarios.refetch()}
          >
            Try again
          </button>
        }
      />
    )
  }

  const list = scenarios.data
  const total = list.length
  const scenario = list[progress.index]
  if (!scenario) return <p className="body-3 text-ink-muted">There are no scenarios for this channel yet.</p>

  if (progress.finished) {
    return (
      <div ref={screen}>
        <Finished
          channel={channel}
          progress={progress}
          total={total}
          onSwitch={onSwitch}
          onRestart={() => {
            setShownBy(claimFocus())
            grade.reset()
            dispatch({ type: 'restart', channel })
          }}
        />
      </div>
    )
  }

  const graded = progress.results[scenario.id]
  const result = graded && resultInReadingOrder(scenario, graded)
  const pending = grade.isPending ? grade.variables.verdict : null

  return (
    <div className="flex flex-col gap-3">
      <div key={scenario.id} ref={screen} className="enter">
        <ScenarioView
          fit
          scenario={scenario}
          evidence={result ? result.redFlags.map((flag) => flag.evidence) : []}
          audioFailed={failedAudio === scenario.id}
          onAudioError={() => {
            setFailedAudio(scenario.id)
          }}
        />
      </div>
      {result ? (
        <ResultPanel
          result={result}
          channel={scenario.type}
          nextLabel={progress.index >= total - 1 ? 'See your score' : 'Next scenario'}
          focusClaim={answered?.scenarioId === scenario.id && answered.round === progress.round ? answered.claim : shownBy}
          onNext={() => {
            setShownBy(claimFocus())
            grade.reset()
            dispatch({ type: 'next', channel, total })
          }}
        />
      ) : (
        <>
          {grade.isError && <ErrorMessage error={describeError(grade.error, GRADE_ERRORS)} />}
          <VerdictButtons
            pending={pending}
            onAnswer={(verdict, claim) => {
              setAnswered({ scenarioId: scenario.id, round: progress.round, claim })
              grade.mutate({ scenario, verdict, round: progress.round })
            }}
          />
        </>
      )}
    </div>
  )
}

/** The public demo: curated scenarios, graded by the API without a model call. */
export function DemoSection() {
  const headingId = useId()
  const idPrefix = useId()
  const [channel, setChannel] = useState<ScenarioType>('email')
  const [state, dispatch] = useReducer(demoReducer, initialDemoState)

  function switchTo(type: ScenarioType) {
    setChannel(type)
    if (state[type].finished) dispatch({ type: 'restart', channel: type })
  }

  const scenarios = useChannelScenarios(channel)
  const progress = state[channel]

  return (
    <section aria-labelledby={headingId} className="mx-auto w-full max-w-6xl px-4 pb-16 pt-24 sm:px-6">
      {/* The hero's action lands here (/#demo), below the floating header: the heading and the whole unit in view. */}
      <div id="demo" className="flex flex-col gap-6 lg:gap-4">
      <Reveal className="flex flex-col gap-2 lg:flex-row lg:items-end lg:justify-between lg:gap-12">
        <h2 id={headingId} className="heading-4 sm:heading-3 lg:shrink-0">
          {demo.heading}
        </h2>
        <p className="body-3 max-w-xl text-ink-muted">{demo.subheading}</p>
      </Reveal>
      <Reveal className="flex min-w-0 flex-col gap-3" delay={80} data-demo-unit="">
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <ChannelTabs idPrefix={idPrefix} selected={channel} onSelect={switchTo} />
          {scenarios.data && !progress.finished && <StepMeter progress={progress} scenarios={scenarios.data} />}
        </div>
        <div
          role="tabpanel"
          id={panelId(idPrefix, channel)}
          aria-labelledby={tabId(idPrefix, channel)}
          className="min-w-0"
        >
          <ChannelPanel key={channel} channel={channel} progress={progress} dispatch={dispatch} onSwitch={switchTo} />
        </div>
      </Reveal>
      </div>
    </section>
  )
}
