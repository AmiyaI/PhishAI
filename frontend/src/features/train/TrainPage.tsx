import {
  BrowserIcon,
  EnvelopeSimpleIcon,
  HourglassMediumIcon,
  PhoneCallIcon,
  PlayIcon,
  SparkleIcon,
} from '@phosphor-icons/react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { queryKeys } from '../../api/queryKeys.ts'
import { useApi } from '../../api/useApi.ts'
import { useScopedMutation } from '../../api/useScopedMutation.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { describeError, isQuotaExceeded, quotaResetMessage, type ErrorCopy } from '../../api/errorMessage.ts'
import type { AttemptResult, QuotaScope, Scenario, ScenarioAudio, ScenarioType, Verdict } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { SegmentedRadio, type SegmentOption } from '../../components/SegmentedRadio.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { CHANNEL_LABELS } from '../../scenario/labels.ts'
import { ResultPanel } from '../../scenario/ResultPanel.tsx'
import { ScenarioSkeleton } from '../../scenario/ScenarioSkeleton.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { VerdictButtons } from '../../scenario/VerdictButtons.tsx'

const CHANNELS: readonly SegmentOption<ScenarioType>[] = [
  { value: 'email', label: CHANNEL_LABELS.email, icon: EnvelopeSimpleIcon },
  { value: 'voice', label: CHANNEL_LABELS.voice, icon: PhoneCallIcon },
  { value: 'web', label: CHANNEL_LABELS.web, icon: BrowserIcon },
]

const GENERATE_ERRORS: ErrorCopy = {
  code: {
    upstream_error: 'The model could not write a scenario this time. Try again.',
    content_blocked: 'The safety filter stopped this scenario. Generate a new one.',
  },
  fallback: 'The scenario was not created. Try again in a moment.',
}

const GRADE_ERRORS: ErrorCopy = {
  status: { 404: 'This scenario is no longer available. Generate a new one.' },
  fallback: 'Your answer was not graded. Try again.',
}

const AUDIO_ERRORS: ErrorCopy = {
  quota: {
    user: 'You have used today’s call audio. Read the transcript instead.',
    global: 'Call audio has reached today’s limit for everyone. Read the transcript instead.',
  },
  code: {
    quota_exceeded: 'Call audio has reached its daily limit. Read the transcript instead.',
    upstream_error: 'The call audio could not be made this time. Read the transcript, or try again.',
  },
  status: {
    404: 'This scenario is no longer available. Generate a new one.',
    409: 'This scenario has no call audio. Read the transcript instead.',
  },
  fallback: 'The call audio did not load. Try again.',
}

/** Whose limit stopped generation (the problem's quota.scope), or neither when the response did not say. */
const QUOTA_REACHED: Record<QuotaScope | 'unknown', { heading: string; reason: string }> = {
  user: {
    heading: 'You have reached today’s limit',
    reason: 'Your account gets a set number of AI requests a day, shared by generating scenarios and checking messages.',
  },
  global: {
    heading: 'PhishAI has reached today’s limit',
    reason: 'All accounts share one daily allowance of AI requests, and it is used up for today.',
  },
  unknown: { heading: 'Today’s limit is reached', reason: 'No more scenarios can be generated today.' },
}

function QuotaReached({ scope, reset }: { scope: QuotaScope | null; reset: string | null }) {
  const { heading, reason } = QUOTA_REACHED[scope ?? 'unknown']
  return (
    <section aria-labelledby="quota-heading" className="enter flex flex-col items-start gap-4 rounded-2xl bg-surface p-6 sm:p-8">
      <HourglassMediumIcon aria-hidden size={32} weight="duotone" className="text-warning" />
      <h2 id="quota-heading" className="heading-5">
        {heading}
      </h2>
      <p className="body-3 text-ink-muted">
        {reason} {reset ?? 'Try again later.'} Your progress so far is saved.
      </p>
      <div className="flex flex-wrap gap-3">
        <Link to="/app/progress" className="btn btn-primary">
          See your progress
        </Link>
        <Link to="/#demo" className="btn btn-secondary">
          Practice with the demo
        </Link>
      </div>
    </section>
  )
}

function EmptyState() {
  return (
    <div className="flex flex-col items-start gap-3 rounded-2xl border border-line p-6 sm:p-8">
      <SparkleIcon aria-hidden size={28} weight="duotone" className="text-accent-ink" />
      <p className="title-2">Pick a channel, then generate your first scenario.</p>
      <p className="body-6 text-ink-muted">
        Each one is written for you, aimed at the warning signs you miss most. Answer it to see the red flags.
      </p>
    </div>
  )
}

/** A presigned recording link, and whether it can still be played. */
type CallAudio = {
  url: string
  /** Epoch milliseconds when the presigned URL stops working. */
  expiresAt: number
  /** Why a new link is needed: it expired, or the player could not load it. */
  stale: 'expired' | 'failed' | null
}

type Round = { scenario: Scenario; result: AttemptResult | null; submitted?: Verdict; audio: CallAudio | null }

const STALE_AUDIO: Record<NonNullable<CallAudio['stale']>, string> = {
  expired: 'The link to this recording has expired.',
  failed: 'The recording did not load.',
}

function callAudio({ url, expiresInSeconds }: ScenarioAudio, receivedAt: number): CallAudio {
  return { url, expiresAt: receivedAt + expiresInSeconds * 1000, stale: null }
}

/**
 * Applies a change to the round only while it is still the round for
 * `scenarioId`. A response can arrive after the learner moved on to a new
 * scenario; it must never land on that one.
 */
function forScenario(scenarioId: string, change: (round: Round) => Round) {
  return (current: Round | null): Round | null => (current?.scenario.id === scenarioId ? change(current) : current)
}

function markAudio(url: string, stale: NonNullable<CallAudio['stale']>) {
  return (round: Round): Round =>
    round.audio?.url === url && round.audio.stale === null ? { ...round, audio: { ...round.audio, stale } } : round
}

export function TrainPage() {
  const api = useApi()
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  const [channel, setChannel] = useState<ScenarioType>('email')
  const [round, setRound] = useState<Round | null>(null)

  const generate = useMutation({
    mutationFn: (type: ScenarioType) => api.generateScenario(type),
    onMutate: () => {
      setRound(null)
    },
    onSuccess: (scenario) => {
      setRound({ scenario, result: null, audio: null })
    },
  })

  // Answers and call audio belong to the scenario on screen: once the learner moves on, their outcome is dropped.
  const scope = round?.scenario.id ?? ''

  const grade = useScopedMutation({
    scope,
    mutationFn: async ({ scenario, verdict }: { scenario: Scenario; verdict: Verdict }) => {
      const result = await api.submitAttempt(scenario.id, verdict)
      // The attempt is recorded even when the learner has moved on and the answer is dropped, so progress is stale either way.
      void queryClient.invalidateQueries({ queryKey: queryKeys.progress(userId) })
      return result
    },
    onSuccess: (result, { scenario, verdict }) => {
      setRound(forScenario(scenario.id, (current) => ({ ...current, result, submitted: verdict })))
    },
  })

  const audio = useScopedMutation({
    scope,
    mutationFn: (scenario: Scenario) => api.createScenarioAudio(scenario.id),
    onSuccess: (response, scenario) => {
      const next = callAudio(response, Date.now())
      setRound(forScenario(scenario.id, (current) => ({ ...current, audio: next })))
    },
  })

  // A presigned link stops working at its expiry; offer a fresh one then rather than a player that fails.
  const roundId = round?.scenario.id
  const live = round?.audio?.stale === null ? round.audio : null
  useEffect(() => {
    if (!roundId || !live) return
    const { url, expiresAt } = live
    const timer = setTimeout(
      () => {
        setRound(forScenario(roundId, markAudio(url, 'expired')))
      },
      Math.max(0, expiresAt - Date.now()),
    )
    return () => {
      clearTimeout(timer)
    }
  }, [roundId, live])

  function start() {
    grade.reset()
    audio.reset()
    generate.mutate(channel)
  }

  const scenario = round?.scenario
  const fetchesAudio = scenario?.type === 'voice' && !scenario.content.audioUrl
  const staleAudio = round?.audio?.stale ?? null
  const needsAudio = fetchesAudio && (!round?.audio || staleAudio !== null)

  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="Train" description="New scenarios aimed at the warning signs you miss most. The difficulty follows your accuracy." />

      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <SegmentedRadio legend="Channel" name="channel" options={CHANNELS} value={channel} onChange={setChannel} disabled={generate.isPending} />
        <button
          type="button"
          className="btn btn-primary self-start sm:self-auto"
          onClick={start}
          disabled={generate.isPending}
          aria-busy={generate.isPending}
        >
          <SparkleIcon aria-hidden size={18} weight="bold" />
          {generate.isPending ? 'Generating' : round ? 'New scenario' : 'Generate scenario'}
        </button>
      </div>

      {generate.isPending ? (
        <ScenarioSkeleton label="Writing your scenario" />
      ) : generate.isError && isQuotaExceeded(generate.error) ? (
        <QuotaReached scope={generate.error.quota?.scope ?? null} reset={quotaResetMessage(generate.error)} />
      ) : generate.isError ? (
        <ErrorMessage
          error={describeError(generate.error, GENERATE_ERRORS)}
          action={
            <button type="button" className="btn btn-secondary btn-sm" onClick={start}>
              Try again
            </button>
          }
        />
      ) : round ? (
        <div className="flex flex-col gap-4">
          <div key={round.scenario.id} className="enter">
            <ScenarioView
              scenario={round.scenario}
              evidence={round.result ? round.result.redFlags.map((flag) => flag.evidence) : []}
              audioUrl={round.audio?.url}
              onAudioError={() => {
                const url = round.audio?.url
                if (url) setRound(forScenario(round.scenario.id, markAudio(url, 'failed')))
              }}
            />
          </div>
          {needsAudio && (
            <div className="flex flex-col items-start gap-3">
              {staleAudio && <p className="caption-2 text-ink-muted">{STALE_AUDIO[staleAudio]}</p>}
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={audio.isPending}
                aria-busy={audio.isPending}
                onClick={() => {
                  audio.mutate(round.scenario)
                }}
              >
                <PlayIcon aria-hidden size={16} weight="fill" />
                {audio.isPending ? 'Loading the call' : staleAudio ? 'Load the call again' : 'Play the call'}
              </button>
              {audio.isError && <ErrorMessage error={describeError(audio.error, AUDIO_ERRORS)} />}
            </div>
          )}
          {round.result ? (
            <ResultPanel
              result={round.result}
              channel={round.scenario.type}
              submitted={round.submitted}
              nextLabel="Next scenario"
              onNext={start}
            />
          ) : (
            <>
              {grade.isError && <ErrorMessage error={describeError(grade.error, GRADE_ERRORS)} />}
              <VerdictButtons
                pending={grade.isPending ? (grade.input?.verdict ?? null) : null}
                onAnswer={(verdict) => {
                  grade.mutate({ scenario: round.scenario, verdict })
                }}
              />
            </>
          )}
        </div>
      ) : (
        <EmptyState />
      )}
    </div>
  )
}
