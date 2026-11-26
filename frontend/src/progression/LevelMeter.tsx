import type { LevelProgress } from '../api/types.ts'
import { levelProgressLine, nextLevelLine } from './levels.ts'

/**
 * The learner's level as one thin bar and two lines of numbers: how far into this level,
 * and what is left to the next. The numbers carry the meaning, so the bar itself is hidden
 * from assistive technology. It fills from the left on arrival (the interface's bar-fill
 * state), and not at all with motion paused or reduced.
 */
export function LevelBar({ level, label }: { level: LevelProgress; label?: string }) {
  return (
    <div className="flex flex-col gap-2">
      <div aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
        <div className="bar-fill h-full w-full origin-left rounded-full bg-accent" style={{ transform: `scaleX(${String(level.fraction)})` }} />
      </div>
      <p className="flex flex-wrap justify-between gap-x-4 gap-y-1 caption-2 text-ink-muted tabular-nums">
        <span>
          {label && <span className="sr-only">{label}: </span>}
          {levelProgressLine(level)}
        </span>
        <span>{nextLevelLine(level)}</span>
      </p>
    </div>
  )
}
