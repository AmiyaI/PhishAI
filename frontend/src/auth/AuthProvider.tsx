import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { queryKeys } from '../api/queryKeys.ts'
import { keepRememberedRoundOf } from '../progression/lastRound.ts'
import { keepSoundSettingsOf } from '../reward/sound/soundStore.ts'
import { AuthError } from './errors.ts'
import type { AuthService } from './service.ts'
import { AMPLIFY_STORAGE_PREFIX } from './storedSession.ts'
import { AuthContext, type AuthState, type Session } from './useAuth.ts'

/** Reads the session. Fails closed: if it cannot be read, the visitor is treated as signed out. */
async function readSession(service: AuthService): Promise<AuthState> {
  try {
    const user = await service.getCurrentUser()
    return user ? { status: 'signed-in', user } : { status: 'signed-out', reason: 'none' }
  } catch (error) {
    console.error('Could not read the current session.', error)
    // The code that reads sessions never arrived: say so, so the pages can offer a reload.
    if (error instanceof AuthError && error.code === 'load-failed') return { status: 'load-failed' }
    return { status: 'signed-out', reason: 'none' }
  }
}

function userIdOf(state: AuthState): string | null {
  return state.status === 'signed-in' ? state.user.userId : null
}

/**
 * What this tab remembers for a learner (lastRound.ts), and their sound settings on this device (soundStore.ts), belong to the signed in account only:
 * a signed in session keeps its own entry and drops every other, a signed out one drops all.
 * Run on every applied session, the first read after a reload included, so entries left by an
 * account that is no longer signed in never outlive it. While the session is still loading, or
 * the sign in code failed to load (a reload reads the same session), nothing is decided.
 */
function retainLearnerStorage(state: AuthState) {
  if (state.status === 'signed-in') {
    keepRememberedRoundOf(state.user.userId)
    keepSoundSettingsOf(state.user.userId)
  } else if (state.status === 'signed-out' || state.status === 'unavailable') {
    keepRememberedRoundOf(null)
    keepSoundSettingsOf(null)
  }
}

/**
 * Amplify writes a session as several keys, one after another, and other tabs
 * hear each write. Reading on the first event could catch a half written
 * session (tokens gone, or a new user with no tokens yet) and sign the visitor
 * out, so a burst of events is read once, after it has settled.
 */
const STORAGE_SETTLE_MS = 150

/** True for a `storage` event that may mean another tab signed in, out, or refreshed the tokens. */
function isSessionStorageEvent(event: StorageEvent): boolean {
  // `key` is null when the whole storage was cleared.
  return event.key === null || event.key.startsWith(AMPLIFY_STORAGE_PREFIX)
}

export function AuthProvider({ service, children }: { service: AuthService | null; children: ReactNode }) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<AuthState>(service ? { status: 'loading' } : { status: 'unavailable' })
  /**
   * The signed in session, a new object on every sign in, sign out and account switch: what a
   * request or a callback captured when it started is compared with it by identity, so a late
   * result from an earlier session (even of the same account) is dropped (useSessionGuard,
   * client.ts). The ref is the truth at call time; `session` is the one renders see.
   */
  const sessionRef = useRef<Session | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  /** Bumped by every applied session, so a read that started earlier cannot overwrite a newer one. */
  const generation = useRef(0)

  // Without Cognito nobody can be signed in: nothing a learner left in this tab stays.
  useEffect(() => {
    if (!service) retainLearnerStorage({ status: 'unavailable' })
  }, [service])

  /**
   * Every session change goes through here. When the account changes (signed
   * out, expired, or another account signed in), whatever the previous one
   * left in the query and mutation caches is dropped before anything renders
   * with the new session, and its pending reads are cancelled. The signed in
   * routes are keyed by the user id (ProtectedRoute), so page state goes too. Every such
   * change starts a new session object, so nothing begun under the old one can write into it.
   */
  const applySession = useCallback(
    (next: AuthState) => {
      generation.current += 1
      const nextUserId = userIdOf(next)
      if (nextUserId !== (sessionRef.current?.userId ?? null)) {
        sessionRef.current = nextUserId === null ? null : { userId: nextUserId }
        void queryClient.cancelQueries({ queryKey: queryKeys.allAccounts })
        queryClient.removeQueries({ queryKey: queryKeys.allAccounts })
        queryClient.getMutationCache().clear()
        setSession(sessionRef.current)
      }
      retainLearnerStorage(next)
      // The same account read again changes nothing, so nothing re-renders.
      setState((previous) =>
        nextUserId !== null && userIdOf(previous) === nextUserId && previous.status === 'signed-in' && next.status === 'signed-in' && previous.user.email === next.user.email
          ? previous
          : next,
      )
    },
    [queryClient],
  )

  /** Reads the session and applies it, unless another change was applied while the read was in flight. */
  const read = useCallback(
    async (onlyIfChanged: boolean) => {
      if (!service) return
      const started = generation.current
      const next = await readSession(service)
      if (generation.current !== started) return
      const signedInAs = sessionRef.current?.userId ?? null
      if (onlyIfChanged && userIdOf(next) === signedInAs) return
      // Another tab ended the session (or this one's tokens are gone): the visitor chose that, so go home.
      applySession(next.status === 'signed-out' && signedInAs !== null ? { status: 'signed-out', reason: 'signed-out' } : next)
    },
    [service, applySession],
  )

  const refresh = useCallback(() => read(false), [read])

  /**
   * Reads the session once the shared storage has settled, unless nothing changed: what another
   * tab's `storage` event does, and what the API client asks for when the shared token store
   * holds another account's token than this page's session (client.ts), so the page takes up
   * the account that is really signed in through the same path, never as an expiry.
   */
  const settle = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const sessionMayHaveChanged = useCallback(() => {
    clearTimeout(settle.current)
    settle.current = setTimeout(() => {
      void read(true)
    }, STORAGE_SETTLE_MS)
  }, [read])
  useEffect(
    () => () => {
      clearTimeout(settle.current)
    },
    [],
  )

  useEffect(() => {
    void read(false)
    return () => {
      generation.current += 1
    }
  }, [read])

  // Amplify's own events fire only in the tab that caused them. Another tab
  // changes the shared localStorage (a `storage` event here) and a tab that was
  // hidden may have missed it, so the session is re-read on both, and on any
  // change of account this tab starts over.
  useEffect(() => {
    if (!service) return
    const onStorage = (event: StorageEvent) => {
      if (isSessionStorageEvent(event)) sessionMayHaveChanged()
    }
    const onVisibility = () => {
      if (document.visibilityState === 'visible') void read(true)
    }
    window.addEventListener('storage', onStorage)
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      window.removeEventListener('storage', onStorage)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [service, read, sessionMayHaveChanged])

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

  const currentSession = useCallback(() => sessionRef.current, [])

  const value = useMemo(
    () => ({ state, session, service, refresh, signOut, expireSession, currentSession, sessionMayHaveChanged }),
    [state, session, service, refresh, signOut, expireSession, currentSession, sessionMayHaveChanged],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}
