import { ArrowCounterClockwiseIcon, ArrowRightIcon, ArrowUpIcon, CalendarCheckIcon, SealCheckIcon, TriangleIcon } from '@phosphor-icons/react'
import { useId, useMemo, useRef, type CSSProperties, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { ErrorDescription } from '../../api/errorMessage.ts'
import type { RoundSummary as Summary } from '../../api/types.ts'
import { useAnnouncement } from '../../components/announce.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import type { FocusClaim } from '../../components/focusHandoff.ts'
import { useFocusHandoff } from '../../components/useFocusHandoff.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { BadgeArt } from '../../progression/badges/BadgeArt.tsx'
import { roundCallsLine, roundStatusNote, score, streakChangeLine } from '../../progression/copy.ts'
import { formatAward, levelName, levelProgressLine, nextLevelLine } from '../../progression/levels.ts'
import { LADDER, stepStyle } from '../../reward/ladder.ts'
import { summaryMoment, type Reveal } from '../../reward/moments.ts'
import { momentMotion, useMomentPlayback } from '../../reward/playback.ts'
import { useMomentSound } from '../../reward/sound/useMomentSound.ts'
import { useCountUp } from '../../reward/useCountUp.ts'

/** The summary’s first parts (the heading, the score, the level and its bar): on screen from the first frame, they only settle into place. */
const LEAD_PARTS = 3

/** A part of the summary that rises into place in reading order. */
function Rise({ order, className = '', children }: { order: number; className?: string; children: ReactNode }) {
  return (
    <div className={`moment-rise ${className}`} data-lead={order < LEAD_PARTS ? '' : undefined} style={{ '--order': order } as CSSProperties}>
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

/**
 * The biggest thing the round earned besides a plain level (which the level bar says itself): a
 * new title or an achievement. Its card takes its place early, quiet, so the panel never holds an
 * empty space; the words form in it last, as a band of light passes through and its glass edge lights.
 */
function RevealCard({ reveal }: { reveal: Reveal }) {
  const icon =
    reveal.kind === 'achievement' ? (
      // The badge's glass assembles round its glyph as it arrives with its words (styles/moments.css, timed by the step).
      <span className="moment-reveal-badge shrink-0">
        <BadgeArt id={reveal.achievement.id} state="earned" size={128} forming />
      </span>
    ) : (
      <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-accent text-on-accent">
        <TriangleIcon size={20} weight="bold" />
      </span>
    )
  return (
    <div className="moment-reveal relative isolate flex items-center gap-3 overflow-hidden rounded-2xl border border-line bg-surface-2 px-3 py-3 sm:px-4" data-kind={reveal.kind} role="note" aria-label={reveal.kind === 'title' ? 'New title' : 'Achievement earned'}>
      <div aria-hidden className="moment-reveal-edge" />
      <div aria-hidden className="moment-reveal-band" />
      {/* The mark and its words arrive as one, so the mark never shows alone. */}
      <div className={`moment-reveal-words flex min-w-0 gap-3 ${reveal.kind === 'achievement' ? 'flex-col items-start sm:flex-row sm:items-center sm:gap-4' : 'items-center'}`}>
        {icon}
        <p className="flex min-w-0 flex-col body-5">
          {reveal.kind === 'title' ? (
            <>
              <span className="heading-6">New title: {reveal.title}.</span>
              {reveal.next && <span className="text-ink-muted">{reveal.next}</span>}
            </>
          ) : (
            <>
              <span className="heading-6">Achievement earned: {reveal.achievement.name}.</span>
              <span className="text-ink-muted">{reveal.achievement.criterion}</span>
            </>
          )}
        </p>
      </div>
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
  /**
   * Whether this summary celebrates: this page answered the round's last message itself and its
   * own completion request returned (RoundPage). Any other shows its final state calmly, at once.
   */
  celebrate: boolean
}

/**
 * The round summary: the peak of a round that earned it, a Glow on the ladder (a Refraction for a
 * new title or a hidden achievement found), and never in the way. The lit panel arrives in reading
 * order: the score, the XP counting up as it pours into the level bar (which fills, and at a new
 * level glints and hands over to the new level), then the single biggest thing earned, revealed
 * last, with anything else listed below. A round that did not earn its light (summaryMoment) is
 * Steady: the same information, calm, with a line about what comes next. Each earned thing is
 * said once. Next round works from the first frame. The moment plays once, only when the round
 * was just completed here, after the page settles, and any key or a press anywhere shows
 * everything at once (playback.ts). All of it is in the page and legible without motion, and
 * follows the site's motion controller (useSectionMotion).
 */
export function RoundSummary({ summary, itemCount, claim, onNextRound, next, startError, onLeave, celebrate }: Props) {
  const stage = useRef<HTMLElement>(null)
  const event = `summary:${summary.roundId}`
  const playback = useMomentPlayback(event, { celebrate })
  const motion = momentMotion(useSectionMotion(stage), playback)
  const moment = useMemo(() => summaryMoment(summary, itemCount), [summary, itemCount])
  // The screen's one sound, its one step's (when the learner turned sound on), once as the moment starts.
  useMomentSound(event, playback, moment.step)
  const timing = LADDER[moment.step].motion
  const { right, answered } = score(summary.calibration)
  const note = roundStatusNote(summary.status)
  const missed = summary.calibration.misses + summary.calibration.falseAlarms
  const phishing = summary.calibration.hits + summary.calibration.misses
  const genuine = summary.calibration.correctRejections + summary.calibration.falseAlarms
  const callsLine = roundCallsLine(summary.calibration)

  // The results arrive after the completion: focus moves to them unless the learner moved it or
  // pressed anything else meanwhile, and then they are announced instead (focusHandoff.ts). The
  // page starts at the top by the same decision.
  const total = answered === 0 ? itemCount : answered
  const { ref: heading, said: arrived, moved } = useFocusHandoff<HTMLHeadingElement>(claim, `Round complete. ${moment.said}`, 'summary', { toTop: true })
  // A heading that took focus says "Round complete" itself; the round's announcer says the rest, once, in the screen's words.
  useAnnouncement(`summary:${summary.roundId}`, moved === null ? '' : moved ? moment.said : arrived)

  const xpFigure = useCountUp<HTMLSpanElement>({ event: `summary:${summary.roundId}`, from: 0, to: summary.xp.total, duration: timing.countUp, delay: timing.stagger * 2, motion, start: playback.ready, format: formatAward })

  const breakdown = [
    { label: 'Right answers', xp: summary.xp.answers },
    { label: 'Round finished', xp: summary.xp.completionBonus },
    { label: 'First round today', xp: summary.xp.firstRoundBonus },
  ].filter((row) => row.xp > 0)

  const bar = { '--from': moment.bar.from, '--to': moment.bar.to, transform: `scaleX(${String(moment.bar.to)})` } as CSSProperties
  // A new title is the reveal's: the bar names the level alone, so each is said once.
  const levelNow = moment.level?.kind === 'title' ? `Level ${String(summary.level.level)}` : levelName(summary.level)

  return (
    <section
      ref={stage}
      aria-labelledby="summary-heading"
      className="moment-stage flex flex-col gap-4"
      data-motion={motion}
      data-step={moment.step}
      data-light={moment.light ? '' : undefined}
      data-wraps={moment.bar.wraps ? '' : undefined}
      style={stepStyle(moment.step)}
    >
      <title>Round complete · PhishAI</title>
      {/* The panel holds everything the first screen needs: the score, the XP into the level, the biggest thing earned and the way on. The detail follows below. Its light only for a round that earned it. */}
      <div className="relative isolate flex flex-col gap-4 overflow-hidden rounded-3xl border border-line bg-surface px-4 pb-6 pt-6 sm:gap-6 sm:px-8 sm:pb-8 sm:pt-8">
        {moment.light && (
          <>
            <div aria-hidden className="moment-light">
              <div className="moment-grain" />
            </div>
            <div aria-hidden className="moment-sweep" />
            <div aria-hidden className="moment-edge" />
          </>
        )}
        <Rise order={0}>
          <h1 data-focus-handoff id="summary-heading" ref={heading} tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">
            Round complete
          </h1>
        </Rise>
        <Rise order={1} className="flex flex-col gap-3">
          <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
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
                Clean round
              </p>
            )}
          </div>
          {moment.forward && <p className="body-3 max-w-[680px]">{moment.forward}</p>}
        </Rise>
        {/* The XP pours into the level: the bar fills from where the round began, and the forward line says what is next. At a new level the old level's name and bar hand over to the new ones: that handover is a plain level's moment. */}
        <Rise order={2} className="flex flex-col gap-2">
          <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
            <p className="flex items-center gap-2 title-4">
              <span className="moment-level-names">
                {moment.bar.was && (
                  <span aria-hidden className="moment-level-was">
                    {moment.bar.was}
                  </span>
                )}
                <span className="moment-level-name">{levelNow}</span>
              </span>
              {moment.level && (
                <span className="moment-level-tag flex items-center gap-1 rounded-full bg-surface-2 px-2 py-0.5 caption-3 text-ink">
                  <ArrowUpIcon aria-hidden size={12} weight="bold" className="text-accent-ink" />
                  <span aria-hidden>New level</span>
                  <span className="sr-only">, New level</span>
                </span>
              )}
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
        {moment.reveal && (
          <Rise order={3}>
            <RevealCard reveal={moment.reveal} />
          </Rise>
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
          {callsLine && (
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
              <p className="body-6 text-ink-muted">{callsLine}</p>
            </Block>
          )}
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
          {/* What else the round earned, each once: the revealed one is in the panel, a clean round is its pill. */}
          {moment.also.length > 0 && (
            <Block title="Also earned">
              <ul className="flex flex-col gap-3">
                {moment.also.map((achievement) => (
                  <li key={achievement.id} className="flex items-center gap-3">
                    <BadgeArt id={achievement.id} state="earned" size={40} />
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
