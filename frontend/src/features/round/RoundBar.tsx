import { useRef, type CSSProperties } from 'react'
import type { Round } from '../../api/types.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { formatXp } from '../../progression/levels.ts'
import { LADDER, stepStyle } from '../../reward/ladder.ts'
import type { AnswerMoment } from '../../reward/moments.ts'
import { useCountUp } from '../../reward/useCountUp.ts'
import { answersXp } from './roundState.ts'

type Segment = 'right' | 'missed' | 'current' | 'ahead'

function segmentOf(round: Round, at: number, index: number): Segment {
  const result = round.items[at]?.result
  if (result) return result.correct ? 'right' : 'missed'
  return at === index ? 'current' : 'ahead'
}

type Props = {
  round: Round
  /** The item on screen. */
  index: number
  /** Its answer's moment, once it is graded; null while the learner reads and decides. */
  moment: AnswerMoment | null
}

/**
 * The round bar: one segment per message, the XP counter and the in-a-row label, kept in view
 * under the site header while the learner scrolls a long message or its feedback. A right
 * answer fills its segment solid, a miss leaves it hollow, so the state never rests on colour.
 *
 * It is flat while the learner reads and decides. After an answer it may carry that answer's
 * earned light (design rules B4): the new segment lights as it fills, the counter counts up as
 * the XP rises into it, and a run of 3, 5 or 8 gains a blue edge with its label. All of it
 * follows the motion controller (useSectionMotion) and is timed by the answer's ladder step.
 */
export function RoundBar({ round, index, moment }: Props) {
  const root = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(root)
  const earned = answersXp(round)
  const step = moment?.step ?? 'steady'
  const fresh = moment !== null && moment.xp > 0
  const counter = useCountUp<HTMLSpanElement>({
    from: fresh ? earned - moment.xp : earned,
    to: earned,
    duration: LADDER[step].motion.countUp,
    // The award rises into the counter's place first, then the number takes it in.
    delay: fresh ? LADDER[step].motion.duration * 0.7 : 0,
    motion,
    format: formatXp,
  })
  // The lit run ends at the item on screen: the segments it covers gain the blue edge.
  const runStart = moment && moment.run >= 3 ? index - moment.run + 1 : -1

  return (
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
            data-run={runStart >= 0 && at >= runStart && at <= index ? '' : undefined}
            style={runStart >= 0 && at >= runStart && at <= index ? ({ '--at': at - runStart } as CSSProperties) : undefined}
          >
            <span className="moment-segment-fill" />
          </span>
        ))}
      </div>
      {moment?.runLine && (
        <span key={`${round.id}:${String(index)}`} className="moment-run caption-3 whitespace-nowrap">
          {moment.runLine}
        </span>
      )}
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
    </div>
  )
}
