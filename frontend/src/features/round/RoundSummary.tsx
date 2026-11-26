import { ArrowCounterClockwiseIcon, ArrowRightIcon, ArrowUpIcon, CalendarCheckIcon, SealCheckIcon, TriangleIcon } from '@phosphor-icons/react'
import { useEffect, useId, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { ErrorDescription } from '../../api/errorMessage.ts'
import type { RoundSummary as Summary } from '../../api/types.ts'
import { useAnnouncement } from '../../components/announce.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { AchievementMark } from '../../progression/AchievementMark.tsx'
import { calibrationLine, roundStatusNote, score, streakChangeLine } from '../../progression/copy.ts'
import { formatAward, levelName, levelProgressLine, nextLevelLine } from '../../progression/levels.ts'
import { LADDER, stepStyle } from '../../reward/ladder.ts'
import { summaryMoment, type Reveal } from '../../reward/moments.ts'
import { useCountUp } from '../../reward/useCountUp.ts'
import { useScreenTop } from './useScreenTop.ts'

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

/** "Also earned: Clean round, No overreach." for what the reveal did not play. */
function AlsoEarned({ also }: { also: readonly string[] }) {
  if (also.length === 0) return null
  const names = also.map((line) => line.replace(/^Achievement earned: /, '').replace(/\.$/, ''))
  return <span className="mt-1 block caption-2 text-ink-muted">Also earned: {names.join(', ')}.</span>
}

/** The biggest thing the round earned, revealed last: a level, a new title or an achievement. */
function RevealCard({ reveal, level, also }: { reveal: Reveal; level: Summary['level']; also: readonly string[] }) {
  if (reveal.kind === 'achievement') {
    return (
      <div className="moment-reveal relative isolate flex items-center gap-3 overflow-hidden rounded-2xl bg-surface-2 px-3 py-3 sm:px-4" data-kind="achievement" role="note" aria-label="Achievement earned">
        <div aria-hidden className="moment-reveal-band" />
        <AchievementMark achievement={reveal.achievement} />
        <p className="flex min-w-0 flex-col body-5">
          <span className="heading-6">Achievement earned: {reveal.achievement.name}.</span>
          <span>{reveal.achievement.criterion}</span>
          <AlsoEarned also={also} />
        </p>
      </div>
    )
  }
  return (
    <div className="moment-reveal relative isolate flex items-center gap-3 overflow-hidden rounded-2xl bg-surface-2 px-3 py-3 sm:px-4" data-kind={reveal.kind} role="note" aria-label="Level reached">
      <div aria-hidden className="moment-reveal-band" />
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-on-accent">
        {reveal.kind === 'title' ? <TriangleIcon size={20} weight="bold" /> : <ArrowUpIcon size={20} weight="bold" />}
      </span>
      <p className="flex min-w-0 flex-col body-5">
        <span className="heading-6">{reveal.kind === 'title' ? `New title: ${reveal.title}.` : `${reveal.levels} reached.`}</span>
        <span>{reveal.kind === 'title' ? `${reveal.levels} reached. You are now ${levelName(level)}.` : `You are now ${levelName(level)}.`}</span>
        <AlsoEarned also={also} />
      </p>
    </div>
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
 * The round summary: the peak of every round, a Glow on the ladder (a Refraction for a new title
 * or a hidden achievement found), and never in the way. The lit panel arrives in reading order:
 * the score, the XP counting up as it pours into the level bar (which fills, and at a new level
 * glints and fills again), then the single biggest thing earned, revealed last, with anything
 * else listed in words. Next round works from the first frame, and any key or a press on the
 * page shows everything at once. All of it is in the page and legible without motion; the light
 * and the sequence follow the site's motion controller (useSectionMotion), so they hold off
 * screen and are gone when the visitor pauses animations or prefers reduced motion.
 */
export function RoundSummary({ summary, itemCount, claim, onNextRound, next, startError, onLeave }: Props) {
  const stage = useRef<HTMLElement>(null)
  const sectionMotion = useSectionMotion(stage)
  // Skipped: everything at its final state at once, as when motion is paused.
  const [skipped, setSkipped] = useState(false)
  const motion = skipped ? 'still' : sectionMotion
  const moment = useMemo(() => summaryMoment(summary, itemCount), [summary, itemCount])
  const timing = LADDER[moment.step].motion
  const { right, answered } = score(summary.calibration)
  const note = roundStatusNote(summary.status)
  const missed = summary.calibration.misses + summary.calibration.falseAlarms
  const phishing = summary.calibration.hits + summary.calibration.misses
  const genuine = summary.calibration.correctRejections + summary.calibration.falseAlarms

  // The results arrive after the completion: focus moves to them unless the learner moved it or
  // pressed anything else meanwhile, and then they are announced instead (focusHandoff.ts).
  const total = answered === 0 ? itemCount : answered
  const { ref: heading, said: arrived, moved } = useFocusHandoff<HTMLHeadingElement>(claim, `Round complete. ${moment.said}`, 'summary')
  useScreenTop(`summary:${summary.roundId}`)
  // A heading that took focus says "Round complete" itself; the round's announcer says the rest, once, in the screen's words.
  useAnnouncement(`summary:${summary.roundId}`, moved === null ? '' : moved ? moment.said : arrived)

  const xpFigure = useCountUp<HTMLSpanElement>({ from: 0, to: summary.xp.total, duration: timing.countUp, delay: timing.stagger * 2, motion, format: formatAward })

  // Any key, or a press anywhere on the page, skips the sequence. Nothing ever waits on it.
  useEffect(() => {
    const skip = () => {
      setSkipped(true)
    }
    window.addEventListener('keydown', skip, { once: true })
    window.addEventListener('pointerdown', skip, { once: true })
    const done = setTimeout(() => {
      window.removeEventListener('keydown', skip)
      window.removeEventListener('pointerdown', skip)
    }, timing.total)
    return () => {
      clearTimeout(done)
      window.removeEventListener('keydown', skip)
      window.removeEventListener('pointerdown', skip)
    }
  }, [timing.total])

  const breakdown = [
    { label: 'Right answers', xp: summary.xp.answers },
    { label: 'Round finished', xp: summary.xp.completionBonus },
    { label: 'First round today', xp: summary.xp.firstRoundBonus },
  ].filter((row) => row.xp > 0)

  const bar = { '--from': moment.bar.from, '--to': moment.bar.to, transform: `scaleX(${String(moment.bar.to)})` } as CSSProperties

  return (
    <section ref={stage} aria-labelledby="summary-heading" className="moment-stage flex flex-col gap-4" data-motion={motion} data-step={moment.step} data-wraps={moment.bar.wraps ? '' : undefined} style={stepStyle(moment.step)}>
      <title>Round complete · PhishAI</title>
      {/* The lit panel holds everything the first screen needs: the score, the XP into the level, the biggest thing earned and the way on. The detail follows below. */}
      <div className="relative isolate flex flex-col gap-4 overflow-hidden rounded-3xl border border-line bg-surface px-4 pb-6 pt-6 sm:gap-6 sm:px-8 sm:pb-8 sm:pt-8">
        <div aria-hidden className="moment-light">
          <div className="moment-grain" />
        </div>
        <div aria-hidden className="moment-sweep" />
        <div aria-hidden className="moment-edge" />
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
            <span className="heading-3 tabular-nums">
              <span ref={xpFigure} aria-hidden />
              <span className="sr-only">{formatAward(summary.xp.total)}</span>
            </span>
            <span className="body-5">earned this round</span>
          </p>
          {moment.clean && (
            <p className="moment-clean flex items-center gap-2 self-center rounded-full border border-line px-3 py-1 title-4">
              <SealCheckIcon aria-hidden size={18} weight="fill" className="text-accent-ink" />
              Clean round. All {total} right.
            </p>
          )}
        </Rise>
        {/* The XP pours into the level: the bar fills from where the round began, and the forward line says what is next. At a new level the old level's name and bar hand over to the new ones. */}
        <Rise order={3} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <p className="moment-level-names title-4">
              {moment.bar.was && (
                <span aria-hidden className="moment-level-was">
                  {moment.bar.was}
                </span>
              )}
              <span className="moment-level-now">{levelName(summary.level)}</span>
            </p>
            <p className="moment-level-now caption-2 text-ink-muted tabular-nums">{levelProgressLine(summary.level)}</p>
          </div>
          <div aria-hidden className="moment-level-track relative h-2 w-full overflow-hidden rounded-full bg-surface-3">
            {moment.bar.wraps && <div className="moment-level-old" style={{ '--from': moment.bar.from } as CSSProperties} />}
            <div className="moment-level-fill h-full w-full origin-left rounded-full bg-accent" style={bar} />
            {moment.bar.wraps && <div className="moment-level-glint" />}
          </div>
          <p className="moment-level-now caption-2 text-ink-muted tabular-nums">{nextLevelLine(summary.level)}</p>
        </Rise>
        {moment.reveal && <RevealCard reveal={moment.reveal} level={summary.level} also={moment.also} />}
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
        {/* No entrance: the way on is there, and works, from the first frame. */}
        <div className="flex flex-wrap gap-3">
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
        </div>
      </div>

      {note && <p className="rounded-xl border border-line px-4 py-3 body-5">{note}</p>}

      <Rise order={10} className="grid items-start gap-4 sm:grid-cols-2">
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
