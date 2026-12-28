import { CALLBACK_PATH, sameSitePath } from '../../auth/redirect.ts'

/**
 * Where to go once the sign-in at Google or Apple is done.
 *
 * It is kept in this tab's session storage and never sent anywhere: not to Cognito or the
 * provider (Amplify could carry it in `state`), and not in an address. So it is still here when
 * the person comes back without signing in, which a `state` is not for, and nothing outside the
 * site can choose it. It is a page of the signed in app and nothing else, without what follows
 * a `#`, where an invitation link has its secret (src/features/team/invitationLink.ts).
 */
const KEY = 'phishai-sign-in-return'

function appPage(raw: string): string | null {
  const path = sameSitePath(raw)?.split('#')[0]
  if (path === undefined || !/^\/app(?:[/?]|$)/.test(path)) return null
  // Never back to the callback itself, which would have nothing to finish.
  return path.startsWith(CALLBACK_PATH) ? null : path
}

/** Called as the browser leaves for the provider: null forgets what an earlier attempt left. */
export function rememberReturnPath(raw: string | null): void {
  const path = raw === null ? null : appPage(raw)
  try {
    if (path === null) window.sessionStorage.removeItem(KEY)
    else window.sessionStorage.setItem(KEY, path)
  } catch {
    // Storage refused: the person lands on Home, or on the invitation if the tab still has one.
  }
}

/** The page the person was going to, or null. Checked again: storage is only as good as what is in it. */
export function returnPath(): string | null {
  try {
    const stored = window.sessionStorage.getItem(KEY)
    return stored === null ? null : appPage(stored)
  } catch {
    return null
  }
}
