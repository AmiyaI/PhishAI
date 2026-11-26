import { hashKey, useQueryClient, type QueryKey, type UseQueryResult } from '@tanstack/react-query'
import { useCallback, useEffect, useState, useSyncExternalStore } from 'react'

/**
 * What the server said during this visit to a screen, never what the cache held from an
 * earlier one. A decision that acts on the server's state (start a round only if none is
 * open) is made on `read` alone:
 *
 * - `unknown`: nothing was asked yet and nothing is on its way. It never lasts: the screen
 *   then asks the server itself.
 * - `loading`: this visit's read is on its way (also a retry after a failure).
 * - `failed`: the latest read failed, whatever earlier reads of this visit said. Data from
 *   before it, cached or read here, is not an answer: another device may have changed things
 *   since, and the failure is what the server said last.
 * - `read`: the latest read (or a write this visit made from a server response) succeeded
 *   during this visit. A background read on its way after it keeps showing it; an action that
 *   must not act on old data (a start) still asks the server again itself (RoundPage).
 */
export type VisitRead<T> = { kind: 'unknown' } | { kind: 'loading' } | { kind: 'failed'; error: unknown } | { kind: 'read'; data: T }

/**
 * The visit's read of `query` (whose key is `queryKey`). A query that did not ask the server
 * when the screen opened (fresh cached data, or a read that was cancelled) is asked now.
 * Counted on the query's own data updates since this component mounted, so data cached before
 * the visit cannot pass for an answer, and only while the latest attempt is not a failure, so
 * an earlier success never outranks a later failed read.
 */
export function useVisitRead<T>(query: UseQueryResult<T>, queryKey: QueryKey): VisitRead<T> {
  const cache = useQueryClient().getQueryCache()
  const hash = hashKey(queryKey)
  // The query as it stood when the screen opened: updates after this are the visit's.
  const [atOpen] = useState(() => {
    const opened = cache.get(hash)
    return { query: opened, updates: opened?.state.dataUpdateCount ?? 0 }
  })
  const subscribe = useCallback(
    (notify: () => void) =>
      cache.subscribe((event) => {
        if (event.query.queryHash === hash) notify()
      }),
    [cache, hash],
  )
  const answered = useSyncExternalStore(subscribe, () => {
    const now = cache.get(hash)
    if (now?.state.data === undefined) return false
    // A query made anew since (dropped and asked again) starts counting from nothing.
    const before = now === atOpen.query ? atOpen.updates : 0
    return now.state.dataUpdateCount > before
  })

  // `isError` is the latest attempt's outcome: set by a failed read, cleared only by a later success or write.
  const read: VisitRead<T> =
    answered && query.data !== undefined && !query.isError
      ? { kind: 'read', data: query.data }
      : query.fetchStatus !== 'idle'
        ? { kind: 'loading' }
        : query.isError
          ? { kind: 'failed', error: query.error }
          : { kind: 'unknown' }

  const { refetch } = query
  const unknown = read.kind === 'unknown'
  useEffect(() => {
    if (unknown) void refetch()
  }, [unknown, refetch])
  return read
}
