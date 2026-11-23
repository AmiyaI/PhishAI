import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { queryKeys } from '../api/queryKeys.ts'
import type { AuthService } from './service.ts'
import { AuthContext, type AuthState } from './useAuth.ts'

/** Reads the session. Fails closed: if it cannot be read, the visitor is treated as signed out. */
async function readSession(service: AuthService): Promise<AuthState> {
  try {
    const user = await service.getCurrentUser()
    return user ? { status: 'signed-in', user } : { status: 'signed-out', reason: 'none' }
  } catch (error) {
    console.error('Could not read the current session.', error)
    return { status: 'signed-out', reason: 'none' }
  }
}

function userIdOf(state: AuthState): string | null {
  return state.status === 'signed-in' ? state.user.userId : null
}

export function AuthProvider({ service, children }: { service: AuthService | null; children: ReactNode }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<AuthState>(service ? { status: 'loading' } : { status: 'unavailable' })
  const userId = useRef<string | null>(null)

  /**
   * Every session change goes through here. When the account changes (signed
   * out, expired, or another account signed in), whatever the previous one
   * left in the query and mutation caches is dropped before anything renders
   * with the new session, and its pending reads are cancelled.
   */
  const applySession = useCallback(
    (next: AuthState) => {
      const nextUserId = userIdOf(next)
      if (nextUserId !== userId.current) {
        void queryClient.cancelQueries({ queryKey: queryKeys.allAccounts })
        queryClient.removeQueries({ queryKey: queryKeys.allAccounts })
        queryClient.getMutationCache().clear()
        userId.current = nextUserId
      }
      setState(next)
    },
    [queryClient],
  )

  const refresh = useCallback(async () => {
    if (service) applySession(await readSession(service))
  }, [service, applySession])

  useEffect(() => {
    if (!service) return
    let current = true
    void readSession(service).then((next) => {
      if (current) applySession(next)
    })
    return () => {
      current = false
    }
  }, [service, applySession])

  const signOut = useCallback(async () => {
    if (!service) return
    try {
      await service.signOut()
    } catch (error) {
      // Amplify clears the local session even when revoking the refresh token fails.
      console.error('Sign out could not revoke the session with Cognito.', error)
    }
    applySession({ status: 'signed-out', reason: 'signed-out' })
  }, [service, applySession])

  const expireSession = useCallback(() => {
    // Without Cognito there is no session to end; the state stays 'unavailable'.
    if (!service) return
    applySession({ status: 'signed-out', reason: 'expired' })
    service.signOut().catch((error: unknown) => {
      console.error('Could not clear the rejected session.', error)
    })
  }, [service, applySession])

  const value = useMemo(
    () => ({ state, service, refresh, signOut, expireSession }),
    [state, service, refresh, signOut, expireSession],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}
