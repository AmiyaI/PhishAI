import { useMutation, type UseMutationOptions, type UseMutationResult } from '@tanstack/react-query'
import { useCallback } from 'react'
import { useAuth } from '../auth/useAuth.ts'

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

/**
 * `useMutation` for calls made on behalf of the signed in session. A response (or failure)
 * that arrives after the session changed runs none of its callbacks, so a late result cannot
 * write an earlier session's data into the cache or into the next session's screen. The
 * guard is the one of the render that sent the call.
 */
export function useSessionMutation<D, E = Error, V = void, C = unknown>(options: UseMutationOptions<D, E, V, C>): UseMutationResult<D, E, V, C> {
  const sameSession = useSessionGuard()
  const { onSuccess, onError, onSettled } = options
  const guarded: UseMutationOptions<D, E, V, C> = { ...options }
  if (onSuccess) guarded.onSuccess = (...args) => (sameSession() ? onSuccess(...args) : undefined)
  if (onError) guarded.onError = (...args) => (sameSession() ? onError(...args) : undefined)
  if (onSettled) guarded.onSettled = (...args) => (sameSession() ? onSettled(...args) : undefined)
  return useMutation(guarded)
}
