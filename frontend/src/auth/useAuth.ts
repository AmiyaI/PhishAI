import { createContext, use } from 'react'
import type { AuthService, AuthUser } from './service.ts'

export type AuthState =
  | { status: 'unavailable' }
  | { status: 'loading' }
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
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function useAuth(): AuthContextValue {
  const value = use(AuthContext)
  if (!value) throw new Error('useAuth must be used inside AuthProvider.')
  return value
}
