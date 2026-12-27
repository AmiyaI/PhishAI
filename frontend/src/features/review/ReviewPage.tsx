import { ArrowUpIcon } from '@phosphor-icons/react'
import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { ApiError } from '../../api/client.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { ReviewItem, ReviewResult, Verdict } from '../../api/types.ts'
import { useSessionGuard } from '../../api/useSessionMutation.ts'
import { useScopedMutation } from '../../api/useScopedMutation.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { claimFocus, handOffFocus, type FocusClaim } from '../../components/focusHandoff.ts'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { REVIEW_ANSWER_UNCONFIRMED, reviewXpLine } from '../../progression/copy.ts'
import { formatAward, levelsGainedLine } from '../../progression/levels.ts'
import { useProgression, useProgressionChanged, useReviews } from '../../progression/queries.ts'
import { CallAudioButton } from '../../scenario/CallAudioButton.tsx'
import { resultInReadingOrder } from '../../scenario/readingOrder.ts'
import { ResultPanel } from '../../scenario/ResultPanel.tsx'
import { ScenarioSkeleton } from '../../scenario/ScenarioSkeleton.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { useCallAudio } from '../../scenario/useCallAudio.ts'
import { VerdictButtons } from '../../scenario/VerdictButtons.tsx'

const LOAD_ERRORS: ErrorCopy = { fallback: 'Your review list did not load. Try again.' }
// A failure may come after the review was recorded. The request names no attempt, so a
// retry replays only a recorded right answer; after a wrong one it is another try.
const ANSWER_ERRORS: ErrorCopy = { fallback: REVIEW_ANSWER_UNCONFIRMED }

/** `claim`: when its answer was pressed, so its feedback takes focus only while that answer is the newest action (ResultPanel). */
type Answered = { item: ReviewItem; verdict: Verdict; result: ReviewResult; claim: FocusClaim }

function missedOn(missedAt: string, timeZone: string | undefined): string {
  const date = new Date(missedAt)
  if (Number.isNaN(date.getTime())) return ''
  try {
    return `Missed on ${new Intl.DateTimeFormat('en-US', { month: 'long', day: 'numeric', ...(timeZone ? { timeZone } : {}) }).format(date)}`
  } catch {
    return `Missed on ${new Intl.DateTimeFormat('en-US', { month: 'long', day: 'numeric' }).format(date)}`
  }
}

function QueueLine({ count, xpLeft }: { count: number; xpLeft: number | undefined }) {
  return (
    <p className="body-5 text-ink-muted">
      <span className="tabular-nums">{count}</span> to review.{' '}
      {xpLeft === undefined ? '' : reviewXpLine(xpLeft, 'Each right answer')}
    </p>
  )
}

export function ReviewPage() {
  const reviews = useReviews()
  const progression = useProgression()
  const progressionChanged = useProgressionChanged()
  // Messages tried on this visit: a wrong answer stays on the list for next time, but not in front of you again today.
  const [tried, setTried] = useState<ReadonlySet<string>>(new Set())
  const [answered, setAnswered] = useState<Answered | null>(null)
  const [gone, setGone] = useState(false)
  const sameSession = useSessionGuard()
  // What the learner is looking at changed under their hands (Next message, Done, a message that left the list): focus follows to its heading.
  const heading = useRef<HTMLHeadingElement>(null)
  const [handoffs, setHandoffs] = useState(0)
  /** When the learner did what leads to the handoff (an answer, Next): any focus change of theirs since keeps focus where they put it. */
  const handoffFrom = useRef<FocusClaim | null>(null)
  useLayoutEffect(() => {
    // Also after a refused answer came back, for that answer's press: only if focus is still where the learner left it (focusHandoff.ts).
    const claim = handoffFrom.current
    if (handoffs > 0 && claim) handOffFocus(heading.current, claim)
  }, [handoffs])

  const queue = useMemo(
    () => [...(reviews.data ?? [])].sort((a, b) => b.missedAt.localeCompare(a.missedAt)),
    [reviews.data],
  )
  const untried = queue.filter((entry) => !tried.has(entry.scenario.id))
  // The answered message stays on screen with its feedback even after it has left the list.
  const current = answered?.item ?? untried[0]
  const scenario = current?.scenario
  const audio = useCallAudio(scenario, (id, session) => session.api.createPoolItemAudio(id))

  const answer = useScopedMutation({
    scope: scenario?.id ?? '',
    mutationFn: async ({ id, verdict, claim }: { id: string; verdict: Verdict; claim: FocusClaim }, session) => {
      try {
        return await session.api.answerReviewItem(id, verdict)
      } catch (error) {
        // 404: it already left the list (answered right on another device). Refresh the list and move on.
        if (error instanceof ApiError && error.status === 404 && sameSession()) {
          // The next message replaces the one answered: its heading follows this answer's press.
          handoffFrom.current = claim
          setGone(true)
          setTried((previous) => new Set(previous).add(id))
          setHandoffs((count) => count + 1)
          void reviews.refetch()
        }
        throw error
      }
    },
    onSuccess: (result, { verdict, claim }) => {
      if (current) setAnswered({ item: current, verdict, result, claim })
    },
    // The XP was paid and the message left the list, whatever is on screen now.
    onRecorded: () => {
      progressionChanged({ reviews: true })
    },
  })

  function next() {
    handoffFrom.current = claimFocus()
    if (answered) setTried((previous) => new Set(previous).add(answered.item.scenario.id))
    setAnswered(null)
    setGone(false)
    setHandoffs((count) => count + 1)
  }

  const timeZone = progression.data?.timeZone
  const xpLeft = progression.data?.today.reviewXpLeft

  let body
  if (reviews.isPending) {
    body = <ScenarioSkeleton label="Loading your review list" />
  } else if (reviews.isError && !current) {
    body = (
      <ErrorMessage
        error={describeError(reviews.error, LOAD_ERRORS)}
        action={
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              void reviews.refetch()
            }}
          >
            Try again
          </button>
        }
      />
    )
  } else if (!current) {
    body =
      queue.length === 0 ? (
        <div className="flex flex-col items-start gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <h2 ref={heading} tabIndex={-1} className="body-3 focus:outline-none">
            Nothing to review. Messages you miss in a round come back here.
          </h2>
          <Link to="/app" className="btn btn-secondary btn-sm">
            Back to Home
          </Link>
        </div>
      ) : (
        <div className="flex flex-col items-start gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <h2 ref={heading} tabIndex={-1} className="body-3 focus:outline-none">
            You went through your list. The ones you missed stay here for next time.
          </h2>
          <div className="flex flex-wrap gap-3">
            <Link to="/app" className="btn btn-secondary btn-sm">
              Back to Home
            </Link>
            <Link to="/app/round" state={{ start: true }} className="btn btn-primary btn-sm">
              Start a round
            </Link>
          </div>
        </div>
      )
  } else if (scenario) {
    const result = answered && resultInReadingOrder(scenario, answered.result)
    const hasNext = untried.some((entry) => entry.scenario.id !== scenario.id)
    const gained = result ? levelsGainedLine(result.levelsGained) : null
    body = (
      <div className="flex flex-col gap-4">
        {gone && <p className="caption-1 text-ink-muted">The message before this one is no longer in your list.</p>}
        <h2 ref={heading} tabIndex={-1} className="caption-1 text-ink-muted focus:outline-none">
          {missedOn(current.missedAt, timeZone) || 'A message you missed'}
        </h2>
        <div key={scenario.id} className="enter">
          <ScenarioView
            headingLevel={2}
            scenario={scenario}
            evidence={result ? result.redFlags.map((flag) => flag.evidence) : []}
            audioUrl={audio.url}
            onAudioError={audio.failed}
            audioRef={audio.playerRef}
            fit={!result}
          />
        </div>
        <CallAudioButton audio={audio} />

        {/* What the award adds, for screen readers, once per answer. The verdict itself is read from the outcome's heading, which takes focus, so it is not said twice. */}
        <p className="sr-only" role="status" aria-live="polite">
          {result ? `${result.xpAwarded > 0 ? `${formatAward(result.xpAwarded)}.` : 'No XP for this one.'}${gained ? ` ${gained} reached.` : ''}` : ''}
        </p>

        {result ? (
          <ResultPanel
          headingLevel={2}
            result={result}
            channel={scenario.type}
            submitted={answered.verdict}
            focusClaim={answered.claim}
            nextLabel={hasNext ? 'Next message' : 'Done'}
            onNext={next}
            award={result.xpAwarded > 0 ? <span className="caption-1 text-accent-ink tabular-nums">{formatAward(result.xpAwarded)}</span> : undefined}
          >
            {gained && (
              <p className="flex items-center gap-2 title-4">
                <ArrowUpIcon aria-hidden size={18} weight="bold" className="text-accent-ink" />
                {gained} reached.
              </p>
            )}
          </ResultPanel>
        ) : (
          <>
            {answer.isError && <ErrorMessage error={describeError(answer.error, ANSWER_ERRORS)} />}
            <VerdictButtons
              pending={answer.isPending ? (answer.input?.verdict ?? null) : null}
              onAnswer={(verdict, claim) => {
                handoffFrom.current = claim
                answer.mutate({ id: scenario.id, verdict, claim })
              }}
            />
          </>
        )}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        title="Review"
        description="Messages you missed in rounds come back here. Get one right and it leaves the list."
      >
        {reviews.data && queue.length > 0 && <QueueLine count={queue.length} xpLeft={xpLeft} />}
      </PageHeader>
      {body}
    </div>
  )
}
