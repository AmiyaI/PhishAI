import {
  BrowserIcon,
  EnvelopeSimpleIcon,
  HourglassMediumIcon,
  PhoneCallIcon,
  PlayIcon,
  SparkleIcon,
} from '@phosphor-icons/react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { useApi } from '../../api/useApi.ts'
import { describeError, isQuotaExceeded, quotaResetMessage, type ErrorCopy } from '../../api/errorMessage.ts'
import type { AttemptResult, Scenario, ScenarioType, Verdict } from '../../api/types.ts'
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
  code: {
    quota_exceeded: 'You have used today’s call audio. Read the transcript instead.',
    upstream_error: 'The call audio could not be made this time. Read the transcript, or try again.',
  },
  status: {
    404: 'This scenario is no longer available. Generate a new one.',
    409: 'This scenario has no call audio. Read the transcript instead.',
  },
  fallback: 'The call audio did not load. Try again.',
}

function QuotaReached({ reset }: { reset: string | null }) {
  return (
    <section aria-labelledby="quota-heading" className="enter flex flex-col items-start gap-4 rounded-2xl bg-surface p-6 sm:p-8">
      <HourglassMediumIcon aria-hidden size={32} weight="duotone" className="text-warning" />
      <h2 id="quota-heading" className="heading-5">
        You have reached today’s limit
      </h2>
      <p className="body-3 text-ink-muted">
        Each account gets a set number of generated scenarios a day. {reset ?? 'Try again later.'} Your progress so far
        is saved.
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

type Round = { scenario: Scenario; result: AttemptResult | null; submitted?: Verdict; audioUrl: string | null }

export function TrainPage() {
  const api = useApi()
  const queryClient = useQueryClient()
  const [channel, setChannel] = useState<ScenarioType>('email')
  const [round, setRound] = useState<Round | null>(null)

  const generate = useMutation({
    mutationFn: (type: ScenarioType) => api.generateScenario(type),
    onMutate: () => {
      setRound(null)
    },
    onSuccess: (scenario) => {
      setRound({ scenario, result: null, audioUrl: null })
    },
  })

  const grade = useMutation({
    mutationFn: ({ scenario, verdict }: { scenario: Scenario; verdict: Verdict }) => api.submitAttempt(scenario.id, verdict),
    onSuccess: (result, { verdict }) => {
      setRound((current) => (current ? { ...current, result, submitted: verdict } : current))
      void queryClient.invalidateQueries({ queryKey: ['progress'] })
    },
  })

  const audio = useMutation({
    mutationFn: (scenario: Scenario) => api.createScenarioAudio(scenario.id),
    onSuccess: ({ url }) => {
      setRound((current) => (current ? { ...current, audioUrl: url } : current))
    },
  })

  function start() {
    grade.reset()
    audio.reset()
    generate.mutate(channel)
  }

  const scenario = round?.scenario
  const needsAudio = scenario?.type === 'voice' && !scenario.content.audioUrl && !round?.audioUrl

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
        <QuotaReached reset={quotaResetMessage(generate.error)} />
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
              audioUrl={round.audioUrl ?? undefined}
            />
          </div>
          {needsAudio && (
            <div className="flex flex-col items-start gap-3">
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
                {audio.isPending ? 'Loading the call' : 'Play the call'}
              </button>
              {audio.isError && <ErrorMessage error={describeError(audio.error, AUDIO_ERRORS)} />}
            </div>
          )}
          {round.result ? (
            <ResultPanel result={round.result} submitted={round.submitted} nextLabel="Next scenario" onNext={start} />
          ) : (
            <>
              {grade.isError && <ErrorMessage error={describeError(grade.error, GRADE_ERRORS)} />}
              <VerdictButtons
                pending={grade.isPending ? grade.variables.verdict : null}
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
