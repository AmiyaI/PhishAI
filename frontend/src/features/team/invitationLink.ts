/**
 * An invitation link and what this tab remembers of it.
 *
 * The link's secret is after the `#`, which a browser never sends: it reaches no server log and
 * no other site's referrer. The page takes it out of the address before anything else reads it
 * and keeps it in this tab's session storage, so it survives signing in or making an account
 * first. It goes to the API in the body of two requests (preview, join) and nowhere else.
 */
export const JOIN_PATH = '/app/join'

const KEY = 'phishai-team-invitation'
/** The contract's TeamInvitationSecret (scripts/team-disclosure.test.ts holds the two together). */
export const INVITATION_SECRET = /^[A-Za-z0-9_-]{20,200}$/

/** For a browser that refuses storage: the link then works until the page is reloaded. */
let kept: string | null = null

export function invitationUrl(origin: string, token: string): string {
  return `${origin}${JOIN_PATH}#${token}`
}

/** Called once, before the router reads the address. */
export function rememberInvitation(page: Pick<Window, 'location' | 'history'>): void {
  const { pathname, search, hash } = page.location
  if (pathname.replace(/\/$/, '') !== JOIN_PATH || hash === '') return
  const token = hash.slice(1)
  page.history.replaceState(page.history.state, '', `${pathname}${search}`)
  // A link cut short in a message: whatever an earlier link left is not what was opened now.
  if (!INVITATION_SECRET.test(token)) {
    forgetInvitation()
    return
  }
  kept = token
  try {
    window.sessionStorage.setItem(KEY, token)
  } catch {
    // `kept` holds it.
  }
}

/** The secret of the invitation opened in this tab and not yet answered, or null. */
export function pendingInvitation(): string | null {
  try {
    const stored = window.sessionStorage.getItem(KEY)
    if (stored !== null && INVITATION_SECRET.test(stored)) return stored
  } catch {
    // `kept` holds it.
  }
  return kept
}

/** Joined, turned down or no longer valid: nothing of the link stays. */
export function forgetInvitation(): void {
  kept = null
  try {
    window.sessionStorage.removeItem(KEY)
  } catch {
    // Nothing was stored either.
  }
}
