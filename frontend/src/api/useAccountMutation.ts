import { useMutation, type UseMutationOptions, type UseMutationResult } from '@tanstack/react-query'
import { useCallback } from 'react'
import { useAuth } from '../auth/useAuth.ts'

/**
 * Whether the account that rendered the caller is still the signed in one. Read at call time,
 * not from a render snapshot, so a callback that runs after a sign out or an account switch
 * finds out. The query and mutation caches are cleared on such a change, but a request
 * already in flight is not stopped by that: whatever it brings back must be checked here
 * before it is written anywhere that belongs to an account.
 */
export function useAccountGuard(): () => boolean {
  const { state, currentUserId } = useAuth()
  const origin = state.status === 'signed-in' ? state.user.userId : null
  return useCallback(() => origin !== null && currentUserId() === origin, [origin, currentUserId])
}

/**
 * `useMutation` for calls made on behalf of the signed in account. A response (or failure)
 * that arrives after the account changed runs none of its callbacks, so a late result cannot
 * write the previous account's data back into the cache or into the next account's screen.
 * The guard is the one of the render that sent the call.
 */
export function useAccountMutation<D, E = Error, V = void, C = unknown>(options: UseMutationOptions<D, E, V, C>): UseMutationResult<D, E, V, C> {
  const sameAccount = useAccountGuard()
  const { onSuccess, onError, onSettled } = options
  const guarded: UseMutationOptions<D, E, V, C> = { ...options }
  if (onSuccess) guarded.onSuccess = (...args) => (sameAccount() ? onSuccess(...args) : undefined)
  if (onError) guarded.onError = (...args) => (sameAccount() ? onError(...args) : undefined)
  if (onSettled) guarded.onSettled = (...args) => (sameAccount() ? onSettled(...args) : undefined)
  return useMutation(guarded)
}
