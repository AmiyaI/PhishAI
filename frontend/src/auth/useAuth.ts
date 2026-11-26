import { createContext, use } from 'react'
import type { AuthService, AuthUser } from './service.ts'

export type AuthState =
  | { status: 'unavailable' }
  | { status: 'loading' }
  /**
   * The sign in code could not be fetched, so no session can be read. The visitor is shown
   * as signed out, but nothing stored is deleted: after a reload the same session is read.
   * Only a reload recovers.
   */
  | { status: 'load-failed' }
  /** `reason` says why: the first visit, a sign out the visitor asked for, or a session the API rejected. */
  | { status: 'signed-out'; reason: 'none' | 'signed-out' | 'expired' }
  | { status: 'signed-in'; user: AuthUser }

/**
 * One signed in session: a new object for every sign in, so it tells sessions apart where a
 * user id cannot (signed out and back in as the same account, or A, then B, then A again).
 * Compared by identity only; it carries the user id for convenience.
 */
export type Session = { readonly userId: string }

type AuthContextValue = {
  state: AuthState
  /** The session this render belongs to: null unless signed in. */
  session: Session | null
  /** Null when Cognito is not configured. */
  service: AuthService | null
  /** Re-reads the session, for example after signing in. */
  refresh: () => Promise<void>
  signOut: () => Promise<void>
  /** Clears a session the API rejected, so protected pages send the visitor to sign in. */
  expireSession: () => void
  /** The session right now, read at call time (not a render snapshot), or null when signed out. */
  currentSession: () => Session | null
  /**
   * Reads the session again once the shared storage has settled, applying it only if the
   * account changed: for a token of another account in the shared store (client.ts).
   */
  sessionMayHaveChanged: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const value = use(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider.')
  return value
}

/** The signed in account, for pages under ProtectedRoute. Throws anywhere else rather than guessing. */
export function useSignedInUser(): AuthUser {
  const { state } = useAuth()
  if (state.status !== 'signed-in') throw new Error('useSignedInUser must be used on a signed in page.')
  return state.user
}
