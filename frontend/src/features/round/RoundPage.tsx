import { ArrowCounterClockwiseIcon, ArrowRightIcon, MagnifyingGlassIcon, TimerIcon } from '@phosphor-icons/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ApiError } from '../../api/client.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import type { Practice, Round, RoundSummary as Summary, Verdict } from '../../api/types.ts'
import { useApi } from '../../api/useApi.ts'
import { useScopedMutation } from '../../api/useScopedMutation.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { ROUND_MINUTES } from '../../progression/practice.ts'
import { useProgressionChanged } from '../../progression/queries.ts'
import { ScenarioSkeleton } from '../../scenario/ScenarioSkeleton.tsx'
import { PreparingRound } from './PreparingRound.tsx'
import { COMPLETE_ERRORS } from './copy.ts'
import { RoundPlayer } from './RoundPlayer.tsx'
import { RoundSummary } from './RoundSummary.tsx'
import { answeredCount, browserTimeZone, isExpired, newRoundId, nextPosition, roundView, withResult } from './roundState.ts'

const LOAD_ERRORS: ErrorCopy = { fallback: 'Your round did not load. Your answers are saved, so try again.' }
const START_ERRORS: ErrorCopy = { fallback: 'Your round did not start. Try again in a moment.' }
/** A start that keeps finding the pool short after preparing gives up here rather than looping. */
const MAX_PREPARES = 3

/** Where the learner came from asked for a new round (Home's start button), as router state. */
type RoundIntent = { start?: boolean } | null

function Panel({ title, children, icon }: { title: string; children: ReactNode; icon?: ReactNode }) {
  return (
    <section aria-labelledby="round-panel-heading" className="enter flex flex-col items-start gap-4 rounded-2xl border border-line bg-surface p-6 sm:p-8">
      <title>{`${title} · PhishAI`}</title>
      {icon}
      <h1 id="round-panel-heading" className="heading-5 text-balance">
        {title}
      </h1>
      {children}
    </section>
  )
}

function RoundSkeleton({ label }: { label: string }) {
  return (
    <div className="flex flex-col gap-4">
      <title>Round · PhishAI</title>
      <div aria-hidden className="flex flex-col gap-3">
        <div className="skeleton h-8 w-36 rounded-full" />
        <div className="skeleton h-7 w-44" />
        <div className="skeleton h-1.5 w-full rounded-full" />
      </div>
      <ScenarioSkeleton label={label} />
    </div>
  )
}

function OtherWays() {
  return (
    <div className="flex flex-wrap gap-3">
      <Link to="/app/review" className="btn btn-secondary">
        <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
        Review past misses
      </Link>
      <Link to="/app/analyze" className="btn btn-secondary">
        <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
        Check a real message
      </Link>
    </div>
  )
}

/** The open round, or null when none is open (the API answers 404). */
async function currentRoundOrNone(load: () => Promise<Round>): Promise<Round | null> {
  try {
    return await load()
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

/**
 * A practice round: 8 items one at a time, graded by the server, then the summary. The
 * open round lives on the server, so it survives a reload and another device: this page
 * always asks for it first and resumes at its first unanswered item.
 */
export function RoundPage() {
  const api = useApi()
  const { userId } = useSignedInUser()
  const queryClient = useQueryClient()
  const changed = useProgressionChanged()
  const location = useLocation()
  const navigate = useNavigate()
  const wantsStart = (location.state as RoundIntent)?.start === true
  const roundKey = queryKeys.currentRound(userId)

  const current = useQuery({
    queryKey: roundKey,
    queryFn: () => currentRoundOrNone(() => api.getCurrentRound()),
    // Another device may have answered since: always ask the server when the page opens.
    refetchOnMount: 'always',
    staleTime: 0,
  })

  const [position, setPosition] = useState<number | null>(null)
  const [moved, setMoved] = useState(false)
  const [summary, setSummary] = useState<{ summary: Summary; itemCount: number } | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const [prepares, setPrepares] = useState(0)
  const [outOfPractice, setOutOfPractice] = useState(false)
  // One id per start the learner asked for; a retry of that start (after preparing) reuses it, so the API returns the same round.
  const startId = useRef<string | null>(null)

  const start = useMutation({
    mutationFn: (roundId: string) => api.startRound(roundId, browserTimeZone()),
    onSuccess: ({ round }) => {
      queryClient.setQueryData(roundKey, round)
      setSummary(null)
      setPosition(null)
      setMoved(false)
      setPrepares(0)
      setNow(Date.now())
      changed({ reviews: true })
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === 'pool_exhausted') setPrepares((count) => count + 1)
      if (error instanceof ApiError && error.code === 'out_of_practice') setOutOfPractice(true)
    },
  })

  const beginStart = useCallback(
    ({ fresh }: { fresh: boolean }) => {
      if (start.isPending) return
      if (fresh || startId.current === null) startId.current = newRoundId()
      setOutOfPractice(false)
      start.mutate(startId.current)
    },
    [start],
  )

  // Home's start button: begin a round unless one is still open to resume. Once only, and the intent is cleared so a reload resumes instead.
  const autoStarted = useRef(false)
  useEffect(() => {
    if (!wantsStart || current.data === undefined || autoStarted.current) return
    autoStarted.current = true
    void navigate('.', { replace: true, state: null })
    if (current.data?.status === 'open' && !isExpired(current.data, Date.now())) return
    startId.current = newRoundId()
    start.mutate(startId.current)
  }, [wantsStart, current.data, navigate, start])

  // Answers are refused once the round expires: switch to the expired state at that moment, not on the next press.
  const expiresAt = current.data ? Date.parse(current.data.expiresAt) : null
  useEffect(() => {
    if (expiresAt === null) return
    const wait = expiresAt - Date.now()
    if (wait <= 0) return
    const timer = setTimeout(
      () => {
        setNow(Date.now())
      },
      Math.min(wait + 50, 2_147_000_000),
    )
    return () => {
      clearTimeout(timer)
    }
  }, [expiresAt])

  const round = current.data ?? undefined
  const view = roundView({ round: current.data, error: current.error, summary, position, now })
  const item = view.kind === 'item' ? view.round.items[view.index] : undefined

  const answer = useScopedMutation({
    scope: item ? `${view.kind === 'item' ? view.round.id : ''}:${item.scenario.id}` : '',
    mutationFn: async ({ roundId, itemId, verdict }: { roundId: string; itemId: string; verdict: Verdict }) => {
      try {
        const result = await api.answerRoundItem(roundId, itemId, verdict)
        // Recorded on the server whatever the screen shows now, so the cache takes it either way.
        queryClient.setQueryData<Round | null>(roundKey, (value) => (value && value.id === roundId ? withResult(value, itemId, result) : value))
        changed({ reviews: !result.correct })
        return result
      } catch (error) {
        // Closed or expired, or gone: the server's view of the round decides what to show next.
        if (error instanceof ApiError && (error.status === 409 || error.status === 404)) {
          setNow(Date.now())
          void queryClient.invalidateQueries({ queryKey: roundKey })
        }
        throw error
      }
    },
  })

  const complete = useMutation({
    mutationFn: (value: Round) => api.completeRound(value.id),
    onSuccess: (result, value) => {
      setSummary({ summary: result, itemCount: value.items.length })
      queryClient.setQueryData(roundKey, null)
      changed({ reviews: true })
    },
  })

  function next(from: Round, index: number) {
    const target = nextPosition(from, index)
    if (target === 'finish') {
      if (!complete.isPending) complete.mutate(from)
      return
    }
    answer.reset()
    setPosition(target)
    setMoved(true)
  }

  const startError = start.isError ? start.error : null
  const practice: Practice | null = startError instanceof ApiError && startError.code === 'pool_exhausted' ? startError.practice : null
  const roundOpen = view.kind === 'item' || view.kind === 'finish'

  if (start.isPending) return <RoundSkeleton label="Starting your round" />

  if (!roundOpen && outOfPractice) {
    return (
      <Panel title="You have seen every message we have for now">
        <p className="body-3 max-w-[680px] text-ink-muted">
          Rounds only use messages that are new to you, and you have met them all. More rounds open up when new messages are added. Until then, reviews and the analyzer still earn XP.
        </p>
        <OtherWays />
      </Panel>
    )
  }

  if (!roundOpen && practice) {
    if (prepares > MAX_PREPARES) {
      return (
        <Panel title="Your round is not ready yet">
          <ErrorMessage
            error={{ message: 'New messages were written, but a round still could not be put together. Try again in a few minutes.', reference: null }}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setPrepares(0); beginStart({ fresh: false }) }}>
                Try again
              </button>
            }
          />
        </Panel>
      )
    }
    return (
      <PreparingRound
        key={prepares}
        practice={practice}
        onReady={() => {
          beginStart({ fresh: false })
        }}
        onOutOfPractice={() => {
          setOutOfPractice(true)
        }}
      />
    )
  }

  switch (view.kind) {
    case 'loading':
      return <RoundSkeleton label="Loading your round" />
    case 'failed':
      return (
        <Panel title="Your round did not load">
          <ErrorMessage
            error={describeError(view.error, LOAD_ERRORS)}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => void current.refetch()}>
                Try again
              </button>
            }
          />
        </Panel>
      )
    case 'summary':
      return <RoundSummary summary={view.summary} itemCount={view.itemCount} starting={start.isPending} onNextRound={() => { beginStart({ fresh: true }) }} />
    case 'none':
      return (
        <Panel title="No round in progress">
          <p className="body-3 max-w-[680px] text-ink-muted">A round is 8 messages you have not seen before, about 3 minutes. Your answers are saved as you go.</p>
          {startError && <ErrorMessage error={describeError(startError, START_ERRORS)} />}
          <div className="flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary btn-lg" onClick={() => { beginStart({ fresh: startError === null }) }}>
              {startError ? 'Try again' : 'Start a round'}
              <ArrowRightIcon aria-hidden size={18} weight="bold" />
            </button>
            <Link to="/app" className="btn btn-ghost btn-lg">
              Home
            </Link>
          </div>
        </Panel>
      )
    case 'expired':
      return (
        <Panel title="This round timed out" icon={<TimerIcon aria-hidden size={32} weight="duotone" className="text-accent-ink" />}>
          <p className="body-3 max-w-[680px] text-ink-muted">
            Rounds close {ROUND_MINUTES} minutes after they start. You answered {answeredCount(view.round)} of {view.round.items.length}, and those answers kept their XP. A new round starts fresh.
          </p>
          {startError && <ErrorMessage error={describeError(startError, START_ERRORS)} />}
          <div className="flex flex-wrap gap-3">
            <button type="button" className="btn btn-primary btn-lg" onClick={() => { beginStart({ fresh: startError === null }) }}>
              Start a new round
              <ArrowRightIcon aria-hidden size={18} weight="bold" />
            </button>
            <Link to="/app" className="btn btn-ghost btn-lg">
              Home
            </Link>
          </div>
        </Panel>
      )
    case 'finish':
      return (
        <Panel title={`All ${String(view.round.items.length)} answered`}>
          <p className="body-3 max-w-[680px] text-ink-muted">Your answers are saved. See what the round earned.</p>
          {complete.isError && <ErrorMessage error={describeError(complete.error, COMPLETE_ERRORS)} />}
          <button
            type="button"
            className="btn btn-primary btn-lg"
            disabled={complete.isPending}
            aria-busy={complete.isPending}
            onClick={() => {
              if (!complete.isPending) complete.mutate(view.round)
            }}
          >
            {complete.isPending ? 'Adding it up' : 'See your results'}
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </button>
        </Panel>
      )
    case 'item': {
      const playing = view.round
      const itemId = playing.items[view.index]?.scenario.id ?? ''
      return (
        <>
          <title>{`Message ${String(view.index + 1)} of ${String(playing.items.length)} · PhishAI`}</title>
          <RoundPlayer
            round={playing}
            index={view.index}
            last={view.last}
            moved={moved}
            pending={answer.isPending ? (answer.input?.verdict ?? null) : null}
            submitted={answer.data ? answer.input?.verdict : undefined}
            answerError={answer.isError ? answer.error : null}
            completing={complete.isPending}
            completeError={complete.isError ? complete.error : null}
            onAnswer={(verdict) => {
              // One answer at a time; the API also keeps only the first per item.
              if (answer.isPending) return
              // Hold this item on screen: once graded, its feedback stays until the learner moves on.
              setPosition(view.index)
              answer.mutate({ roundId: playing.id, itemId, verdict })
            }}
            onNext={() => {
              next(round ?? playing, view.index)
            }}
          />
        </>
      )
    }
  }
}
