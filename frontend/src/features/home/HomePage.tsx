import { ArrowRightIcon, ArrowCounterClockwiseIcon, MagnifyingGlassIcon, PlayIcon, SnowflakeIcon } from '@phosphor-icons/react'
import { useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import { describeDailyReset } from '../../api/resetTime.ts'
import { useVisitRead, type VisitRead } from '../../api/useVisitRead.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import type { Achievement, OpenRound, Progression, ReviewItem } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { featured, shownAchievements } from '../../progression/achievements.ts'
import { BadgeArt } from '../../progression/badges/BadgeArt.tsx'
import { BIAS_LABELS, calibrationLine, calibrationRatesLine, freezeLine, otherXpLine, practiceReturnsLine, REVISIT_ROUNDS_LINE, reviewXpLine, roundClosesLine, roundLengthLine, streakStatusLine } from '../../progression/copy.ts'
import { LevelBar } from '../../progression/LevelMeter.tsx'
import { levelName } from '../../progression/levels.ts'
import { nextStep, openRoundFacts, roundAvailability, type NextStep, type RoundAvailability } from '../../progression/practice.ts'
import { roundEntry } from '../../progression/roundEntry.ts'
import { ROUND_ABOUT_MINUTES, ROUND_ITEMS } from '../../progression/rules.ts'
import { useProgression, useReviews } from '../../progression/queries.ts'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { readNoteSeen, storeNoteSeen } from './migrationNote.ts'

const ERRORS: ErrorCopy = { fallback: 'Your progress did not load. Try again in a moment.' }
const NEXT_ERRORS: ErrorCopy = { fallback: 'Your next round did not load. Try again in a moment.' }
const TIME = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit' })

function Card({ title, children, id }: { title: string; children: ReactNode; id?: string }) {
  const headingId = useId()
  return (
    <section id={id} aria-labelledby={headingId} className="flex h-full flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
      <h2 id={headingId} className="title-2">
        {title}
      </h2>
      {children}
    </section>
  )
}

/** Answered items of the open round, one segment each; the words beside it carry the count. */
function RoundTrack({ round }: { round: OpenRound }) {
  return (
    <div aria-hidden className="flex gap-1">
      {Array.from({ length: round.itemCount }, (_, index) => (
        <span key={index} className={`h-1.5 flex-1 rounded-full ${index < round.answered ? 'bg-accent' : 'bg-surface-3'}`} />
      ))}
    </div>
  )
}

type StepCopy = { title: string; body: string; action: ReactNode; extra?: ReactNode }

const START = { pathname: '/app/round' }

function stepCopy(step: NextStep, progression: Progression, reviews: number): StepCopy {
  // With no round to play, the best thing left is first and primary: a review when there is one to do, else the analyzer.
  const otherXp = otherXpLine({ reviewItems: reviews, reviewXpLeft: progression.today.reviewXpLeft, analysisXpLeft: progression.today.analysisXpLeft })
  const reviewLink =
    reviews > 0 ? (
      <Link to="/app/review" className="btn btn-primary btn-lg">
        <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
        Review past misses
      </Link>
    ) : null
  const analyzeLink = (
    <Link to="/app/analyze" className={`btn btn-lg ${reviewLink ? 'btn-secondary' : 'btn-primary'}`}>
      <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
      Check a real message
    </Link>
  )
  const first = progression.totalXp === 0 && progression.streak.longest === 0
  switch (step.kind) {
    case 'resume':
      return {
        title: 'Your round is waiting',
        body: `${String(step.round.answered)} of ${String(step.round.itemCount)} answered. It stays open until ${TIME.format(new Date(step.round.expiresAt))}.`,
        action: (
          <Link to="/app/round" className="btn btn-primary btn-lg">
            <PlayIcon aria-hidden size={18} weight="fill" />
            Resume round
          </Link>
        ),
        extra: <RoundTrack round={step.round} />,
      }
    case 'finished':
      return {
        title: 'Your round is finished',
        body: `All ${String(step.round.itemCount)} answered. See what it earned.`,
        action: (
          <Link to="/app/round" className="btn btn-primary btn-lg">
            See your results
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        ),
      }
    case 'expired':
      return {
        title: 'Your last round timed out',
        body: `${roundClosesLine()} The answers you gave kept their XP. Start a new round when you are ready.`,
        action: (
          <Link to="/app/round" state={{ start: true }} className="btn btn-primary btn-lg">
            Start a new round
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        ),
      }
    case 'start': {
      const left = progression.practice.freshRoundsLeft
      return {
        title: first ? 'Start your first round' : 'Your next round is ready',
        body: first
          ? `${String(ROUND_ITEMS)} messages: emails, calls and sign in pages. Decide if each is phishing or real, then see the red flags. About ${String(ROUND_ABOUT_MINUTES)} minutes.`
          : `${roundLengthLine(left > 0)} Each right answer earns XP.`,
        action: (
          <Link to={START} state={{ start: true }} className="btn btn-primary btn-lg">
            {first ? 'Start your first round' : 'Start a round'}
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        ),
        extra:
          left === 0 ? (
            // Ready with no new rounds left: the round is one of spaced revisits (contract 1.11.0).
            <p className="caption-2 text-ink-muted">{REVISIT_ROUNDS_LINE}</p>
          ) : left <= 5 ? (
            <p className="caption-2 text-ink-muted">
              Rounds only use messages that are new to you. At most {left} more {left === 1 ? 'round' : 'rounds'} can be made for now.
            </p>
          ) : undefined,
      }
    }
    case 'prepare':
      return {
        title: 'Your next round needs a moment',
        body: `${String(step.itemsNeeded)} new ${step.itemsNeeded === 1 ? 'message needs' : 'messages need'} to be written for you first. Each takes 10 to 30 seconds.`,
        action: (
          <Link to={START} state={{ start: true }} className="btn btn-primary btn-lg">
            Prepare my round
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        ),
      }
    case 'wait':
      return {
        title: 'New rounds are paused for today',
        body: `Your next round needs ${String(step.itemsNeeded)} new ${step.itemsNeeded === 1 ? 'message' : 'messages'}, and today’s limit for writing them is used up. ${describeDailyReset()}${otherXp ? ` ${otherXp}` : ''}`,
        action: reviewLink ? <>{reviewLink}{analyzeLink}</> : analyzeLink,
      }
    case 'out-of-practice':
      return {
        title: 'There is no new round to start right now',
        body: `A round needs messages you have not met, and not enough are left to make one. ${practiceReturnsLine(step.nextRevisitAt)}${otherXp ? ` Until then: ${otherXp.charAt(0).toLowerCase()}${otherXp.slice(1)}` : ''}`,
        action: reviewLink ? <>{reviewLink}{analyzeLink}</> : analyzeLink,
      }
  }
}

/**
 * The one thing to do next. Its action (start, resume, see results) is offered only once this
 * visit read the learner's progression: what the cache held from an earlier visit may be from
 * before another device opened or finished a round (roundEntry.ts).
 */
function NextStepCard({ progression, reviews, onRetry }: { progression: VisitRead<Progression>; reviews: number; onRetry: () => void }) {
  const id = useId()
  const [now] = useState(() => Date.now())
  const entry = roundEntry(
    progression.kind === 'read' ? { kind: 'read', data: progression.data.openRound ?? null } : progression,
    openRoundFacts,
    now,
  )
  if (progression.kind !== 'read' || entry.kind === 'unknown' || entry.kind === 'loading' || entry.kind === 'failed') {
    return (
      <section aria-labelledby={id} className="flex flex-col items-start gap-4 rounded-2xl border border-line bg-surface p-6 sm:p-8">
        <h2 id={id} className="heading-5 text-balance">
          Your next round
        </h2>
        {entry.kind === 'failed' ? (
          <ErrorMessage
            error={describeError(entry.error, NEXT_ERRORS)}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
                Try again
              </button>
            }
          />
        ) : (
          <div role="status" aria-label="Checking your next round" className="flex w-full flex-col gap-3">
            <div aria-hidden className="skeleton h-4 w-full max-w-md" />
            <div aria-hidden className="skeleton h-11 w-48 rounded-full" />
          </div>
        )}
      </section>
    )
  }
  const step = nextStep(progression.data, now)
  const { title, body, action, extra } = stepCopy(step, progression.data, reviews)
  return (
    <section aria-labelledby={id} className="flex flex-col items-start gap-4 rounded-2xl border border-line bg-surface p-6 sm:p-8">
      <h2 id={id} className="heading-5 text-balance">
        {title}
      </h2>
      <p className="body-3 max-w-[680px] text-pretty text-ink-muted">{body}</p>
      {extra && <div className="w-full max-w-md">{extra}</div>}
      <div className="flex flex-wrap gap-3">{action}</div>
    </section>
  )
}

function StreakCard({ streak, availability }: { streak: Progression['streak']; availability: RoundAvailability }) {
  return (
    <Card title="Streak">
      <p className="flex items-baseline gap-2">
        <span className="heading-3 tabular-nums">{streak.days}</span>
        <span className="title-3 text-ink-muted">{streak.days === 1 ? 'day' : 'days'}</span>
      </p>
      <p className="body-6">{streakStatusLine(streak, availability)}</p>
      {streak.days > 0 && (
        <p className="flex items-start gap-2 caption-2 text-ink-muted">
          <SnowflakeIcon aria-hidden size={16} weight="bold" className="mt-0.5 shrink-0" />
          {freezeLine(streak)}
        </p>
      )}
      {streak.longest > 0 && <p className="caption-2 text-ink-muted tabular-nums">Longest: {streak.longest === 1 ? '1 day' : `${String(streak.longest)} days`}</p>}
    </Card>
  )
}

function ReviewCard({ items, xpLeft, failed }: { items: readonly ReviewItem[] | undefined; xpLeft: number; failed: boolean }) {
  const count = items?.length ?? 0
  return (
    <Card title="Review">
      {items === undefined && !failed ? (
        <div aria-hidden className="flex flex-col gap-2">
          <div className="skeleton h-5 w-40" />
          <div className="skeleton h-4 w-56 max-w-full" />
        </div>
      ) : failed ? (
        <p className="body-6 text-ink-muted">Your review list did not load. It is on the Review page.</p>
      ) : count === 0 ? (
        <p className="body-6 text-ink-muted">Nothing to review. Messages you miss in a round come back here to try again.</p>
      ) : (
        <>
          <p className="body-4 tabular-nums">
            {count} {count === 1 ? 'message' : 'messages'} to try again
          </p>
          <p className="caption-2 text-ink-muted">
            {reviewXpLine(xpLeft, 'Each one you get right')}
          </p>
        </>
      )}
      {count > 0 && (
        <div className="mt-auto">
          <Link to="/app/review" className="btn btn-secondary btn-sm">
            Review them
            <ArrowRightIcon aria-hidden size={16} weight="bold" />
          </Link>
        </div>
      )}
    </Card>
  )
}

function AchievementsCard({ achievements }: { achievements: readonly Achievement[] }) {
  const shown = shownAchievements(achievements)
  const earned = shown.filter((achievement) => achievement.earned)
  // The API gives no dates, so the latest are the last earned in the catalog's order. The plain
  // ones (the day streaks, to be retired) stay on the shelf and are never featured here.
  const featuredEarned = earned.filter(featured)
  const highlight = featuredEarned.length > 0 ? featuredEarned.slice(-3).reverse() : shown.filter((achievement) => !achievement.earned && featured(achievement)).slice(0, 1)
  return (
    <Card title="Achievements">
      <p className="caption-2 text-ink-muted tabular-nums">
        {earned.length} of {shown.length} earned
      </p>
      <ul className="grid gap-3 sm:grid-cols-3">
        {highlight.map((achievement) => (
          <li key={achievement.id} className="flex items-center gap-3">
            <BadgeArt id={achievement.id} state={achievement.earned ? 'earned' : 'locked'} size={40} />
            <div className="flex min-w-0 flex-col">
              <span className="title-4">
                {achievement.name}
                {!achievement.earned && <span className="sr-only">, not earned yet</span>}
              </span>
              <span className="caption-2 text-ink-muted">{achievement.earned ? 'Earned' : `Next: ${achievement.criterion}`}</span>
            </div>
          </li>
        ))}
      </ul>
      <div className="mt-auto">
        <Link to="/app/progress#achievements" className="text-link body-5">
          See all achievements
        </Link>
      </div>
    </Card>
  )
}

function LeanCard({ calibration }: { calibration: Progression['calibration'] }) {
  return (
    <Card title="How your calls lean">
      {calibration.bias && <p className="title-3">{BIAS_LABELS[calibration.bias]}</p>}
      <p className="body-6 text-ink-muted">{calibrationLine(calibration)}</p>
      {calibrationRatesLine(calibration) && <p className="caption-2 text-ink-muted tabular-nums">{calibrationRatesLine(calibration)}</p>}
    </Card>
  )
}

function MigrationNote() {
  const [seen, setSeen] = useState(readNoteSeen)
  if (seen) return null
  return (
    <aside aria-label="About this page" className="flex flex-col items-start gap-3 rounded-xl border border-line px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <p className="body-6">
        Training now comes in rounds of 8, with XP and levels. If you practised here before, those scores are not carried over, so your level starts fresh.
      </p>
      <button
        type="button"
        className="btn btn-secondary btn-sm shrink-0"
        onClick={() => {
          storeNoteSeen()
          setSeen(true)
        }}
      >
        Got it
      </button>
    </aside>
  )
}

function HomeSkeleton() {
  return (
    <div role="status" aria-label="Loading your progress" className="flex flex-col gap-6">
      <div aria-hidden className="flex flex-col gap-3">
        <div className="skeleton h-10 w-64 max-w-full" />
        <div className="skeleton h-2 w-full rounded-full" />
        <div className="skeleton h-4 w-48" />
      </div>
      <div aria-hidden className="skeleton h-56 w-full rounded-2xl" />
      <div aria-hidden className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <div className="skeleton h-44 rounded-2xl" />
        <div className="skeleton h-44 rounded-2xl" />
        <div className="skeleton h-44 rounded-2xl sm:col-span-2 lg:col-span-1" />
      </div>
      <div aria-hidden className="skeleton h-36 w-full rounded-2xl" />
    </div>
  )
}

/** The signed in start page: where the learner stands, and the one thing to do next. */
export function HomePage() {
  const { userId } = useSignedInUser()
  const progression = useProgression()
  const read = useVisitRead(progression, queryKeys.progression(userId))
  const reviews = useReviews()
  const team = useTeamFeature()

  return (
    <div className="flex flex-col gap-6">
      <title>Home · PhishAI</title>
      {progression.data ? (
        <>
          <header className="flex flex-col gap-4">
            <h1 tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">{levelName(progression.data.level)}</h1>
            <LevelBar level={progression.data.level} label="Level progress" />
          </header>
          <MigrationNote />
          <NextStepCard
            progression={read}
            reviews={reviews.data?.length ?? 0}
            onRetry={() => {
              void progression.refetch()
            }}
          />
          {team && <team.HomeCard />}
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <StreakCard streak={progression.data.streak} availability={roundAvailability(progression.data)} />
            <ReviewCard items={reviews.data} xpLeft={progression.data.today.reviewXpLeft} failed={reviews.isError} />
            <div className="sm:col-span-2 lg:col-span-1">
              <LeanCard calibration={progression.data.calibration} />
            </div>
          </div>
          <AchievementsCard achievements={progression.data.achievements} />
        </>
      ) : progression.isError ? (
        <>
          <h1 tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">Home</h1>
          <ErrorMessage
            error={describeError(progression.error, ERRORS)}
            action={
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  void progression.refetch()
                }}
              >
                Try again
              </button>
            }
          />
        </>
      ) : (
        <HomeSkeleton />
      )}
    </div>
  )
}
