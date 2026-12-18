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

/**
 * A return address the router can navigate to: a path on this site, resolved
 * the way the browser resolves it. Browsers read a backslash as a slash, so
 * '/\\evil.example' is the cross origin URL '//evil.example'; comparing the
 * resolved origin catches every such form.
 */
function sameSitePath(raw: string): string | null {
  if (!raw.startsWith('/')) return null
  let url: URL
  try {
    url = new URL(raw, window.location.origin)
  } catch {
    return null
  }
  return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : null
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
