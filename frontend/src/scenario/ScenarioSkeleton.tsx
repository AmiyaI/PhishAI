/** A placeholder shaped like a scenario card and the answer buttons below it. */
export function ScenarioSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="flex flex-col gap-4">
      <div aria-hidden className="overflow-hidden rounded-2xl border border-line bg-surface">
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
      <div aria-hidden className="grid grid-cols-2 gap-3">
        <div className="skeleton h-12 rounded-full" />
        <div className="skeleton h-12 rounded-full" />
      </div>
    </div>
  )
}
