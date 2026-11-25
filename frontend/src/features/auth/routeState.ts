import { sameSitePath } from '../../auth/redirect.ts'

/** What auth pages pass each other through router state. */
export type AuthRouteState = {
  /** Where to return after signing in. */
  from?: string
  /** The API rejected the session. */
  expired?: boolean
  /** A confirmation to show, for example after a password change. */
  notice?: string
  /** Prefills the email field. */
  email?: string
}

export function readAuthRouteState(state: unknown): AuthRouteState {
  if (typeof state !== 'object' || state === null) return {}
  const record = state as Record<string, unknown>
  const result: AuthRouteState = {}
  // Only same site paths are accepted as a return address.
  const from = typeof record['from'] === 'string' ? sameSitePath(record['from']) : null
  if (from !== null) result.from = from
  if (record['expired'] === true) result.expired = true
  if (typeof record['notice'] === 'string') result.notice = record['notice']
  if (typeof record['email'] === 'string') result.email = record['email']
  return result
}
