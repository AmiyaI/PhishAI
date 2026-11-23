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
  if (typeof record['from'] === 'string' && record['from'].startsWith('/') && !record['from'].startsWith('//')) {
    result.from = record['from']
  }
  if (record['expired'] === true) result.expired = true
  if (typeof record['notice'] === 'string') result.notice = record['notice']
  if (typeof record['email'] === 'string') result.email = record['email']
  return result
}
