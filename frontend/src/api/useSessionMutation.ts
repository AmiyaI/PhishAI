import { useMutation, useQueryClient, type QueryExecuteOptions, type QueryKey, type UseMutationOptions, type UseMutationResult } from '@tanstack/react-query'
import { use, useCallback } from 'react'
import { useAuth } from '../auth/useAuth.ts'
import { SessionChangedError, type ApiCalls } from './client.ts'
import { ApiContext } from './useApi.ts'

/**
 * Whether the session that rendered the caller is still the current one. A session is a new
 * object on every sign in, sign out and account switch (AuthProvider), so signing out and
 * back in as the same account, or A then B then A, ends it as surely as another account does.
 * Read at call time, not from a render snapshot. The query and mutation caches are cleared on
 * such a change, but a request already in flight is not stopped by that: whatever it brings
 * back must pass this check before it is written anywhere (a cache, a page's state, storage).
 * The API client drops such responses too (client.ts); this guard covers the callbacks and
 * writes that run after a response arrived but before the session changed was noticed.
 */
export function useSessionGuard(): () => boolean {
  const { session, currentSession } = useAuth()
  return useCallback(() => session !== null && currentSession() === session, [session, currentSession])
}

/** A read made for an action that was cancelled or replaced on its way: it is no answer, whatever the cache holds. */
export class ReadInterruptedError extends Error {
  override name = 'ReadInterruptedError'
}

/**
 * What a mutation's steps run with: everything is bound to the session the action began under.
 * - `api`: the API client, whose every request is sent only while that session is current
 *   (SessionChangedError otherwise, with nothing sent, not even a token fetched).
 * - `read`: a read made now for a decision (a start only if no round is open), through the
 *   query cache. A read that was cancelled or replaced on its way (a cache cleared by a sign
 *   out, an account switch) is never taken for an answer: it throws instead.
 * - `current`: whether that session is still the current one, for any other step.
 */
export type SessionScope = {
  api: ApiCalls
  read: <T, K extends QueryKey>(options: QueryExecuteOptions<T, Error, T, T, K>) => Promise<T>
  current: () => boolean
}

type SessionMutationOptions<D, E, V, C> = Omit<UseMutationOptions<D, E, V, C>, 'mutationFn'> & {
  /** Its requests go through `scope.api` and its reads through `scope.read`, so no step runs under another session. */
  mutationFn: (variables: V, scope: SessionScope) => Promise<D>
}

/**
 * `useMutation` for calls made on behalf of the signed in session. The action is bound to the
 * session it began under, at every step: it does not begin if that session already ended,
 * each request it sends checks the session before it is sent and after it returns, and a read
 * it makes counts only if it really answered. A response (or failure) that arrives after the
 * session changed runs none of its callbacks, so a late result cannot write an earlier
 * session's data into the cache or into the next session's screen.
 */
export function useSessionMutation<D, E = Error, V = void, C = unknown>(options: SessionMutationOptions<D, E, V, C>): UseMutationResult<D, E, V, C> {
  const { session } = useAuth()
  const sameSession = useSessionGuard()
  const client = use(ApiContext)
  const queryClient = useQueryClient()
  const { onSuccess, onError, onSettled, mutationFn } = options
  const guarded: UseMutationOptions<D, E, V, C> = {
    ...options,
    mutationFn: async (variables) => {
      if (!sameSession()) throw new SessionChangedError('The session ended before the action began.')
      const bound = client?.bindTo(session) ?? null
      async function read<T, K extends QueryKey>(query: QueryExecuteOptions<T, Error, T, T, K>): Promise<T> {
        await queryClient.cancelQueries({ queryKey: query.queryKey })
        const before = queryClient.getQueryState(query.queryKey)?.dataUpdateCount ?? 0
        await queryClient.query({ ...query, staleTime: 0 })
        if (!sameSession()) throw new SessionChangedError('The session ended while the action was reading.')
        // A cancelled read resolves with what the cache held before it: only a newer successful update is an answer.
        const state = queryClient.getQueryState<T>(query.queryKey)
        if (state?.status !== 'success' || state.dataUpdateCount <= before) throw new ReadInterruptedError('The read was cancelled before it answered.')
        return state.data as T
      }
      const scope: SessionScope = {
        get api() {
          if (!bound) throw new Error('useSessionMutation needs an ApiProvider to make requests.')
          return bound
        },
        read,
        current: sameSession,
      }
      const result = await mutationFn(variables, scope)
      if (!sameSession()) throw new SessionChangedError('The session ended while the action ran.')
      return result
    },
  }
  if (onSuccess) guarded.onSuccess = (...args) => (sameSession() ? onSuccess(...args) : undefined)
  if (onError) guarded.onError = (...args) => (sameSession() ? onError(...args) : undefined)
  if (onSettled) guarded.onSettled = (...args) => (sameSession() ? onSettled(...args) : undefined)
  return useMutation(guarded)
}
