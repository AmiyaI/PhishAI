import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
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

export function AuthProvider({ service, children }: { service: AuthService | null; children: ReactNode }) {
  const [state, setState] = useState<AuthState>(service ? { status: 'loading' } : { status: 'unavailable' })

  const refresh = useCallback(async () => {
    if (service) setState(await readSession(service))
  }, [service])

  useEffect(() => {
    if (!service) return
    let current = true
    void readSession(service).then((next) => {
      if (current) setState(next)
    })
    return () => {
      current = false
    }
  }, [service])

  const signOut = useCallback(async () => {
    if (!service) return
    try {
      await service.signOut()
    } catch (error) {
      // Amplify clears the local session even when revoking the refresh token fails.
      console.error('Sign out could not revoke the session with Cognito.', error)
    }
    setState({ status: 'signed-out', reason: 'signed-out' })
  }, [service])

  const expireSession = useCallback(() => {
    setState({ status: 'signed-out', reason: 'expired' })
    service?.signOut().catch((error: unknown) => {
      console.error('Could not clear the rejected session.', error)
    })
  }, [service])

  const value = useMemo(
    () => ({ state, service, refresh, signOut, expireSession }),
    [state, service, refresh, signOut, expireSession],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}
