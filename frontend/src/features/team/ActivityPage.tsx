import { PageHeader } from '../../layout/PageHeader.tsx'
import { readErrors } from './errors.ts'
import { activityLine, formatInstant } from './format.ts'
import { useMembership } from './membership.ts'
import { LoadError, TeamSkeleton } from './parts.tsx'
import { useTeamActivity } from './queries.ts'

const ERRORS = readErrors('The activity log did not load. Try again in a moment.')
const MORE_ERRORS = readErrors('The older entries did not load. Try again in a moment.')

/** Who changed what in the team, for its managers. It never says who practised or how they did. */
export function ActivityPage() {
  const { timeZone } = useMembership()
  const activity = useTeamActivity()
  if (!activity.data && !activity.isError) return <TeamSkeleton label="Loading the activity log" />
  const entries = activity.data?.pages.flatMap((page) => page.entries) ?? []
  return (
    <>
      <PageHeader title="Activity" description="Changes to the team, newest first. A name disappears from here when its person leaves." />
      {!activity.data ? (
        <LoadError error={activity.error} copy={ERRORS} onRetry={() => void activity.refetch()} />
      ) : (
        <>
          <ol className="flex flex-col gap-2">
            {entries.map((entry) => (
              <li key={entry.number} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 rounded-xl bg-surface px-4 py-3">
                <p className="body-5 min-w-0 wrap-anywhere">{activityLine(entry)}</p>
                <time dateTime={entry.at} className="caption-2 text-ink-muted tabular-nums">
                  {formatInstant(entry.at, timeZone)}
                </time>
              </li>
            ))}
          </ol>
          {activity.isFetchNextPageError ? (
            <LoadError error={activity.error} copy={MORE_ERRORS} onRetry={() => void activity.fetchNextPage()} />
          ) : activity.hasNextPage ? (
            <button type="button" className="btn btn-secondary self-start" disabled={activity.isFetchingNextPage} aria-busy={activity.isFetchingNextPage} onClick={() => void activity.fetchNextPage()}>
              {activity.isFetchingNextPage ? 'Loading older entries' : 'Show older entries'}
            </button>
          ) : (
            <p className="caption-2 text-ink-muted">That is everything the log holds. Old entries are removed in time.</p>
          )}
        </>
      )}
    </>
  )
}
