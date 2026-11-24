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

type AuthContextValue = {
  state: AuthState
  /** Null when Cognito is not configured. */
  service: AuthService | null
  /** Re-reads the session, for example after signing in. */
  refresh: () => Promise<void>
  signOut: () => Promise<void>
  /** Clears a session the API rejected, so protected pages send the visitor to sign in. */
  expireSession: () => void
  /** The signed in user id right now, read at call time (not a render snapshot), or null. */
  currentUserId: () => string | null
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
