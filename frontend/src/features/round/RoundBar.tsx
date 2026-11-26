import { useRef, type CSSProperties } from 'react'
import type { Round } from '../../api/types.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { formatXp } from '../../progression/levels.ts'
import { LADDER, stepStyle } from '../../reward/ladder.ts'
import { RUN_MARKS, runLabel, type AnswerMoment } from '../../reward/moments.ts'
import { momentMotion, type Playback } from '../../reward/playback.ts'
import { SoundToggle } from '../../reward/sound/SoundControls.tsx'
import { useCountUp } from '../../reward/useCountUp.ts'
import { answersXp } from './roundState.ts'
import { useRoundChrome } from './useRoundChrome.ts'

type Segment = 'right' | 'missed' | 'current' | 'ahead'

function segmentOf(round: Round, at: number, index: number): Segment {
  const result = round.items[at]?.result
  if (result) return result.correct ? 'right' : 'missed'
  return at === index ? 'current' : 'ahead'
}

/** The widest in-a-row label, which keeps its place in the bar so the segments never narrow when one appears. */
const WIDEST_RUN = runLabel(Math.max(...RUN_MARKS))

type Props = {
  round: Round
  /** The item on screen. */
  index: number
  /** Its answer's moment, once it is graded; null while the learner reads and decides. */
  moment: AnswerMoment | null
  /** The answer's earned event (playback.ts), null while the learner decides. */
  event: string | null
  /** How the answer's moment plays, shared with its feedback: once, after the page settles, skippable. */
  playback: Playback
}

/**
 * The round bar: one segment per message, the XP counter, the in-a-row label and the sound switch, kept in view
 * under the site header while the learner scrolls a long message or its feedback, over a frosted
 * band that keeps scrolled content out of view around the header and the bar (useRoundChrome). A
 * right answer fills its segment solid, a miss leaves it hollow, so the state never rests on colour.
 *
 * It is flat while the learner reads and decides. After an answer it may carry that answer's
 * earned light (design rules B4): the new segment lights as it fills, the counter counts up as
 * the XP rises into it, and a run of 3, 5 or 8 gains a blue edge with its label. It plays once per
 * answer: a total that changes later (another device earned XP) shows at once, with no replay.
 * All of it follows the moment's playback and motion controller, timed by the answer's ladder step.
 */
export function RoundBar({ round, index, moment, event, playback }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const motion = momentMotion(useSectionMotion(root), playback)
  useRoundChrome(root)
  const earned = answersXp(round)
  const step = moment?.step ?? 'steady'
  const fresh = moment !== null && moment.xp > 0 && playback.fresh
  const counter = useCountUp<HTMLSpanElement>({
    event: event ?? `deciding:${round.id}:${String(index)}`,
    from: fresh ? earned - moment.xp : earned,
    to: earned,
    duration: LADDER[step].motion.countUp,
    // The award rises into the counter's place first, then the number takes it in.
    delay: fresh ? LADDER[step].motion.duration * 0.7 : 0,
    motion,
    start: playback.ready,
    format: formatXp,
  })
  // The lit run ends at the item on screen: the segments it covers gain the blue edge.
  const runStart = moment && moment.run >= 3 ? index - moment.run + 1 : -1
  const inRun = (at: number) => runStart >= 0 && at >= runStart && at <= index

  return (
    <>
      <div aria-hidden className="round-band" />
      <div
        ref={root}
        className="moment-bar sticky top-20 z-30 flex items-center gap-3 rounded-full border border-line bg-canvas/95 py-1 ps-3 pe-4 backdrop-blur-md"
        data-motion={motion}
        data-phase={moment ? 'result' : 'deciding'}
        data-step={step}
        style={stepStyle(step)}
      >
        <div aria-hidden className="flex flex-1 gap-1">
          {round.items.map((item, at) => (
            <span
              key={item.scenario.id}
              className="moment-segment"
              data-state={segmentOf(round, at, index)}
              data-new={moment !== null && at === index ? '' : undefined}
              data-run={inRun(at) ? '' : undefined}
              // Where the segment sits in the run, so one light crosses the run within the step's own time.
              style={inRun(at) ? ({ '--at': at - runStart, '--span': Math.max(1, (moment?.run ?? 1) - 1) } as CSSProperties) : undefined}
            >
              <span className="moment-segment-fill" />
            </span>
          ))}
        </div>
        {/* The label's place is kept whether it shows or not, so the segments never narrow when it appears. */}
        <span className="moment-run-slot caption-3">
          {/* Drawn by the stylesheet from the attribute, invisible: room only, never words in the page. */}
          <span aria-hidden className="moment-run-room" data-room={WIDEST_RUN} />
          {moment?.runLine && (
            <span key={`${round.id}:${String(index)}`} className="moment-run whitespace-nowrap">
              {moment.runLine}
            </span>
          )}
        </span>
        <p className="caption-1 whitespace-nowrap text-ink-muted tabular-nums">
          {/* The award and the number share one place: "+20" rises into it, then the number counts up from where it was. */}
          <span className="moment-counter">
            <span ref={counter} aria-hidden className="moment-counter-value text-ink" />
            {fresh && (
              <span key={`${round.id}:${String(index)}`} aria-hidden className="moment-chip caption-3">
                +{moment.xp}
              </span>
            )}
          </span>
          <span className="sr-only">{formatXp(earned)} earned in this round so far</span>
          <span aria-hidden className="hidden sm:inline"> this round</span>
        </p>
        {/* The round's sound, one press away and always in view: the bar stays under the header for the whole round. Its margins keep the bar's height. */}
        <SoundToggle className="-my-1 -me-2 size-7" />
      </div>
    </>
  )
}
