import type { RedFlag } from '../api/types.ts'
import { indicatorLabel } from './labels.ts'

/** Red flags numbered to match their highlights in the scenario. A flag with a `label` is called that, not by its category. `plain`: rows with a line above each, for a page without boxes. */
export function FlagList({ flags, labelledBy, plain = false }: { flags: readonly (RedFlag & { label?: string })[]; labelledBy: string; plain?: boolean }) {
  return (
    <ol aria-labelledby={labelledBy} className={plain ? 'grid gap-x-8 gap-y-4 sm:grid-cols-2' : 'flex flex-col gap-3'}>
      {flags.map((flag, index) => (
        <li key={`${flag.category}-${index}`} className={plain ? 'flag-row flex gap-3 line-above pt-4' : 'flex gap-3 rounded-xl bg-surface-3 p-3'}>
          <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-accent caption-3 text-on-accent">
            {index + 1}
          </span>
          <div className="flex min-w-0 flex-col gap-1">
            <span className={plain ? 'title-3' : 'title-4'}>{flag.label ?? indicatorLabel(flag.category)}</span>
            <q className="body-6 break-words text-ink-muted">{flag.evidence}</q>
          </div>
        </li>
      ))}
    </ol>
  )
}
