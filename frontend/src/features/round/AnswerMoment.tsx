import { MountainsIcon } from '@phosphor-icons/react'
import { useRef, type ReactNode } from 'react'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { stepStyle } from '../../reward/ladder.ts'
import type { AnswerMoment as Moment } from '../../reward/moments.ts'
import { momentMotion, type Playback } from '../../reward/playback.ts'

/**
 * The light behind an answer's outcome, inside the result panel (ResultPanel `backdrop`): it
 * sits under the heading row only, so the red flags and the explanation stay on the flat panel.
 * A right answer gets a soft glow behind its tick; a hard catch or a run mark adds one sweep of
 * light across the heading. A miss gets none (Steady). Decoration only, hidden from assistive
 * technology: every moment is said in words on screen and by the round's announcer.
 */
export function AnswerLight() {
  return (
    <div aria-hidden className="moment-answer-light">
      <div className="moment-answer-glow" />
      <div className="moment-answer-edge" />
      <div className="moment-answer-sweep" />
    </div>
  )
}

/**
 * Wraps a round answer's result panel in that answer's moment (design rules B4: earned light on
 * the result panel, after an answer only). It exists only once the answer is graded, takes its
 * timing from the answer's ladder step, and plays by the answer's playback, shared with the round
 * bar: once, after the page settles from the scroll to the feedback, skipped by any key or press.
 */
export function AnswerMoment({ moment, playback, children }: { moment: Moment; playback: Playback; children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null)
  const motion = momentMotion(useSectionMotion(root), playback)
  return (
    <div ref={root} className="moment-answer" data-motion={motion} data-step={moment.step} data-outcome={moment.correct ? 'right' : 'missed'} style={stepStyle(moment.step)}>
      {children}
    </div>
  )
}

/** The line a hard catch leads the feedback with, under the outcome. */
export function HardLine({ line }: { line: string }) {
  return (
    <p className="moment-answer-line mt-1 flex items-center gap-2 title-4">
      <MountainsIcon aria-hidden size={16} weight="bold" className="text-accent-ink" />
      {line}
    </p>
  )
}

/** What a miss on a hard item adds under the outcome: a plain fact, no icon and no light, quieter than the outcome itself. */
export function HardMissLine({ line }: { line: string }) {
  return <p className="mt-1 body-5 text-ink-muted">{line}</p>
}
