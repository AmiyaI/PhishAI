import { ArrowCounterClockwiseIcon, ArrowRightIcon, ArrowUpIcon, CalendarCheckIcon } from '@phosphor-icons/react'
import { useId, useRef, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { ErrorDescription } from '../../api/errorMessage.ts'
import type { RoundSummary as Summary } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { AchievementMark } from '../../progression/AchievementMark.tsx'
import { calibrationLine, roundStatusNote, score, streakChangeLine } from '../../progression/copy.ts'
import { formatAward, levelsGainedLine } from '../../progression/levels.ts'
import { LevelBar } from '../../progression/LevelMeter.tsx'
import { levelName } from '../../progression/levels.ts'
import '../../styles/moments.css'

/** A part of the summary that rises into place in reading order. */
function Rise({ order, className = '', children }: { order: number; className?: string; children: ReactNode }) {
  return (
    <div className={`moment-rise ${className}`} style={{ '--order': order } as CSSProperties}>
      {children}
    </div>
  )
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-2xl bg-surface p-4 sm:p-6">
      <h2 id={id} className="title-2">
        {title}
      </h2>
      {children}
    </section>
  )
}

type Props = {
  summary: Summary
  /** Items the round served, for the score's "of". */
  itemCount: number
  /** The claim of what led to the summary (See your results, an arrival after a reload), retained by the page across the completion. */
  claim: FocusClaim
  onNextRound: () => void
  /**
   * Whether Next round can be pressed: only once this visit read whether a round is open
   * (roundEntry.ts). While that read or a start is on its way it shows so and takes no press;
   * when the read failed its error and a retry take the button's place.
   */
  next: { kind: 'ready' } | { kind: 'busy'; label: string } | { kind: 'failed'; error: ErrorDescription; onRetry: () => void }
  /** The last try at the next round failed. */
  startError: ErrorDescription | null
  /** The learner is going elsewhere: the summary need not be drawn again after a reload. */
  onLeave: () => void
}

/**
 * The round summary: the one celebratory moment, restrained and never in the way. All of it
 * is in the page at once and fully legible without motion; the light and a short entrance
 * follow the site's motion controller (useSectionMotion), so they hold off screen and are
 * gone when the visitor pauses animations or prefers reduced motion. Focus lands on the
 * heading, and the next round is one press away from the first moment.
 */
export function RoundSummary({ summary, itemCount, claim, onNextRound, next, startError, onLeave }: Props) {
  const stage = useRef<HTMLElement>(null)
  const motion = useSectionMotion(stage)
  const { right, answered } = score(summary.calibration)
  const gained = levelsGainedLine(summary.levelsGained)
  const note = roundStatusNote(summary.status)
  const missed = summary.calibration.misses + summary.calibration.falseAlarms
  const phishing = summary.calibration.hits + summary.calibration.misses
  const genuine = summary.calibration.correctRejections + summary.calibration.falseAlarms

  // The results arrive after the completion: focus moves to them unless the learner moved it or
  // pressed anything else meanwhile, and then they are announced instead (focusHandoff.ts).
  const total = answered === 0 ? itemCount : answered
  const { ref: heading, said: arrived } = useFocusHandoff<HTMLHeadingElement>(claim, `Round complete. ${String(right)} of ${String(total)} right, ${formatAward(summary.xp.total)} earned this round.`, 'summary')

  const breakdown = [
    { label: 'Right answers', xp: summary.xp.answers },
    { label: 'Round finished', xp: summary.xp.completionBonus },
    { label: 'First round today', xp: summary.xp.firstRoundBonus },
  ].filter((row) => row.xp > 0)

  return (
    <section ref={stage} aria-labelledby="summary-heading" className="moment-stage flex flex-col gap-4" data-motion={motion}>
      <title>Round complete · PhishAI</title>
      <p className="sr-only" role="status" aria-live="polite">
        {arrived}
      </p>
      {/* The lit panel holds everything the first screen needs: the score, the XP, a level reached and the way on. The detail follows below. */}
      <div className="relative isolate flex flex-col gap-4 overflow-hidden rounded-3xl border border-line bg-surface px-4 pb-6 pt-6 sm:gap-6 sm:px-8 sm:pb-8 sm:pt-8">
        <div aria-hidden className="moment-light">
          <div className="moment-grain" />
        </div>
        <Rise order={0}>
          <h1 data-focus-handoff id="summary-heading" ref={heading} tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">
            Round complete
          </h1>
        </Rise>
        <Rise order={1} className="flex flex-wrap items-end gap-x-8 gap-y-3">
          <p className="flex flex-col">
            <span className="heading-3 tabular-nums">
              {right}
              <span className="heading-6"> of {total}</span>
            </span>
            <span className="body-5">right</span>
          </p>
          <p className="flex flex-col">
            <span className="heading-3 tabular-nums">{formatAward(summary.xp.total)}</span>
            <span className="body-5">earned this round</span>
          </p>
        </Rise>
        {gained && (
          <div className="moment-level flex items-center gap-3 rounded-2xl bg-surface-2 px-3 py-2 sm:px-4" role="note" aria-label="Level reached">
            <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-accent text-on-accent">
              <ArrowUpIcon size={16} weight="bold" />
            </span>
            <p className="body-5">
              <span className="title-4">{gained} reached.</span> You are now {levelName(summary.level)}.
            </p>
          </div>
        )}
        {startError && <ErrorMessage error={startError} />}
        {next.kind === 'failed' && (
          <ErrorMessage
            error={next.error}
            action={
              <button type="button" className="btn btn-secondary btn-sm" onClick={next.onRetry}>
                Try again
              </button>
            }
          />
        )}
        <Rise order={2} className="flex flex-wrap gap-3">
          {next.kind !== 'failed' && (
            <button
              type="button"
              className="btn btn-primary btn-lg"
              onClick={() => {
                if (next.kind === 'ready') onNextRound()
              }}
              aria-disabled={next.kind === 'busy'}
              aria-busy={next.kind === 'busy'}
            >
              {next.kind === 'busy' ? next.label : 'Next round'}
              <ArrowRightIcon aria-hidden size={18} weight="bold" />
            </button>
          )}
          {missed > 0 && (
            <Link to="/app/review" className="btn btn-secondary btn-lg" onClick={onLeave}>
              <ArrowCounterClockwiseIcon aria-hidden size={18} weight="bold" />
              Review what you missed
            </Link>
          )}
          <Link to="/app" className="btn btn-ghost btn-lg" onClick={onLeave}>
            Home
          </Link>
        </Rise>
      </div>

      {note && <p className="rounded-xl border border-line px-4 py-3 body-5">{note}</p>}

      <Rise order={3} className="grid items-start gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Block title="XP">
            <dl className="flex flex-col gap-2">
              {breakdown.map((row) => (
                <div key={row.label} className="flex justify-between gap-4 body-6">
                  <dt>{row.label}</dt>
                  <dd className="tabular-nums">{formatAward(row.xp)}</dd>
                </div>
              ))}
              <div className="flex justify-between gap-4 rounded-lg bg-surface-2 px-3 py-2 body-4">
                <dt>Total</dt>
                <dd className="tabular-nums">{formatAward(summary.xp.total)}</dd>
              </div>
            </dl>
            <LevelBar level={summary.level} label={levelName(summary.level)} />
          </Block>
          <Block title="How you called it">
            <ul className="flex flex-col gap-1 body-6 tabular-nums">
              {phishing > 0 && (
                <li>
                  Phishing caught: {summary.calibration.hits} of {phishing}
                </li>
              )}
              {genuine > 0 && (
                <li>
                  Real messages cleared: {summary.calibration.correctRejections} of {genuine}
                </li>
              )}
            </ul>
            <p className="body-6 text-ink-muted">{calibrationLine(summary.calibration)}</p>
          </Block>
        </div>

        <div className="flex flex-col gap-4">
          <Block title="Streak">
            <p className="flex items-start gap-2 body-6">
              <CalendarCheckIcon aria-hidden size={18} weight="bold" className="mt-0.5 shrink-0 text-accent-ink" />
              {streakChangeLine(summary.streak)}
            </p>
            {summary.streak.milestone !== undefined && <p className="title-4">Milestone: a {summary.streak.milestone} day streak.</p>}
            {summary.streak.longest > 0 && (
              <p className="caption-2 text-ink-muted tabular-nums">
                Longest: {summary.streak.longest} {summary.streak.longest === 1 ? 'day' : 'days'}
              </p>
            )}
          </Block>
          {summary.achievementsEarned.length > 0 && (
            <Block title={summary.achievementsEarned.length === 1 ? 'Achievement earned' : 'Achievements earned'}>
              <ul className="flex flex-col gap-3">
                {summary.achievementsEarned.map((achievement) => (
                  <li key={achievement.id} className="flex items-center gap-3">
                    <AchievementMark achievement={achievement} />
                    <div className="flex min-w-0 flex-col">
                      <span className="title-4">{achievement.name}</span>
                      <span className="caption-2 text-ink-muted">{achievement.criterion}</span>
                    </div>
                  </li>
                ))}
              </ul>
            </Block>
          )}
        </div>
      </Rise>
    </section>
  )
}
