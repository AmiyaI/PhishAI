import { CheckCircleIcon, ClockIcon, MinusCircleIcon, WarningCircleIcon, type Icon } from '@phosphor-icons/react'
import type { TeamTrainingStatus } from '../api/types.ts'

// How a team's training is drawn, for the team pages and for the picture of them on the public page about teams
// (features/business/RecordPreview.tsx), so the two cannot come to look different.

/** More parts than this would be thinner than a phone shows clearly. */
const MAX_SEGMENTS = 25

/** `done`: green, as finished is everywhere else on these pages. `use`: something taken, which is neither good nor bad. */
type Tone = 'done' | 'use'
const FILL: Record<Tone, string> = { done: 'bg-success', use: 'bg-accent' }

/** How many of a few are done, one part for each of them, the way a round's bar shows its messages. A larger team gets the plain bar. */
export function Segments({ done, of, tone = 'done' }: { done: number; of: number; tone?: Tone }) {
  if (of > MAX_SEGMENTS || of < 1) return <Bar done={done} of={of} tone={tone} />
  return (
    <div aria-hidden className="flex w-full gap-1">
      {Array.from({ length: of }, (_, index) => (
        <span key={index} className={`h-2 flex-1 rounded-full ${index < done ? FILL[tone] : 'bg-surface-3'}`} />
      ))}
    </div>
  )
}

/** How much of something is done; the words beside it carry the numbers. */
function Bar({ done, of, tone }: { done: number; of: number; tone: Tone }) {
  return (
    <div aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
      <div className={`bar-fill h-full w-full origin-left rounded-full ${FILL[tone]}`} style={{ transform: `scaleX(${String(of > 0 ? done / of : 0)})` }} />
    </div>
  )
}

/** Each outcome has an icon of its own, so none is told by colour alone. What is still open is neither good nor bad, so it has no colour. */
const MARKS: Record<TeamTrainingStatus, { icon: Icon; weight: 'fill' | 'bold'; colour: string }> = {
  done: { icon: CheckCircleIcon, weight: 'fill', colour: 'text-success' },
  done_late: { icon: CheckCircleIcon, weight: 'bold', colour: 'text-warning' },
  to_do: { icon: ClockIcon, weight: 'bold', colour: 'text-ink-muted' },
  not_done: { icon: WarningCircleIcon, weight: 'fill', colour: 'text-warning' },
  not_expected: { icon: MinusCircleIcon, weight: 'bold', colour: 'text-ink-muted' },
}

/** The icon beside an outcome, which the words next to it say. */
export function TrainingMark({ status, size = 16 }: { status: TeamTrainingStatus; size?: number }) {
  const { icon: Mark, weight, colour } = MARKS[status]
  return <Mark aria-hidden size={size} weight={weight} className={`shrink-0 ${colour}`} />
}
