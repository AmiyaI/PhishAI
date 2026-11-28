/**
 * A placeholder shaped like a scenario card and the answer buttons below it. `reserve` is the landing page's demo: its card holds the
 * room the loaded frame takes, by the frame's own sizing rule (a fitted frame is at most `--fit-max` tall, styles/index.css; on a phone,
 * where it has no cap, a constant between the shipped first messages' heights), and the rows around it are the loaded panel's (gap, answer buttons),
 * so the sections below move by at most the difference between that room and the message's own height when the scenario arrives. A message shorter than the room leaves the demo shorter once it has
 * arrived (the larger is reserved on the wide screens); docs/discoverability.md has the bounds.
 */
export function ScenarioSkeleton({ label, reserve = false }: { label: string; reserve?: boolean }) {
  return (
    <div role="status" aria-label={label} className={`scenario-skeleton flex flex-col ${reserve ? 'gap-3' : 'gap-4'}`} data-reserve={reserve ? '' : undefined}>
      <div aria-hidden data-skeleton-card className="overflow-hidden rounded-2xl border border-line bg-surface">
        <div className="flex flex-col gap-4 bg-surface-2 px-4 py-4 sm:px-6">
          <div className="skeleton h-6 w-3/4" />
          <div className="flex items-center gap-3">
            <div className="skeleton size-10 rounded-full" />
            <div className="flex flex-1 flex-col gap-2">
              <div className="skeleton h-4 w-40" />
              <div className="skeleton h-3 w-56 max-w-full" />
            </div>
          </div>
        </div>
        <div className="flex flex-col gap-3 px-4 py-6 sm:px-6">
          <div className="skeleton h-4 w-full" />
          <div className="skeleton h-4 w-11/12" />
          <div className="skeleton h-4 w-2/3" />
          <div className="skeleton mt-3 h-10 w-44 rounded-lg" />
        </div>
      </div>
      <div aria-hidden className={`grid grid-cols-2 gap-3${reserve ? ' max-sm:py-3' : ''}`}>
        <div className={`skeleton rounded-full ${reserve ? 'h-[3.125rem]' : 'h-12'}`} />
        <div className={`skeleton rounded-full ${reserve ? 'h-[3.125rem]' : 'h-12'}`} />
      </div>
    </div>
  )
}
