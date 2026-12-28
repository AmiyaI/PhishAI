/**
 * Social sign-in through the Cognito domain: the providers, the routes Cognito sends the
 * browser back to, and what a finished redirect means. Pure, so it is shared by the Amplify
 * adapter, the pages and the tests without loading Amplify.
 *
 * The callback path, the sign-out path and the scopes are also in infra/cognito.tf
 * (local.oauth_callback_urls, oauth_logout_urls, oauth_scopes): Cognito accepts only the
 * exact URLs and the scopes the app client allows. scripts/social-sign-in.test.ts keeps them equal.
 */

export type SocialProvider = 'google' | 'apple'

/** In the order the buttons are shown. */
export const SOCIAL_PROVIDERS: readonly SocialProvider[] = ['google', 'apple']

/** What each provider is called on its button (both providers' guidelines allow "Continue with"). */
export const PROVIDER_LABELS: Record<SocialProvider, string> = { google: 'Google', apple: 'Apple' }

/**
 * Where Cognito sends the browser after the provider: a route of this site. Under /app, which the
 * hosting answers with the app's shell (infra/hosting.tf); any other address without a file is its
 * 404 page.
 */
export const CALLBACK_PATH = '/app/auth/callback'

/** Where Cognito's sign out sends the browser back to. */
export const SIGNED_OUT_PATH = '/'

/**
 * The scopes the redirect asks for. The access token must carry aws.cognito.signin.user.admin,
 * the scope the API's authorizer requires of every signed in route (infra/api.tf); a token
 * from Cognito's token endpoint has it only when the request asks for it.
 */
export const OAUTH_SCOPES = ['openid', 'email', 'aws.cognito.signin.user.admin'] as const

/** Why a redirect sign-in did not finish, each with its own copy (redirectMessage). */
export type RedirectFailure =
  /** The person closed or declined the provider's page, or came back with the browser's Back button. */
  | 'cancelled'
  /** The email belongs to a password account the provider cannot vouch for (backend/src/phishai/signin_link.py). */
  | 'password-account'
  /** The environment takes no new accounts (signup_mode waitlist) and this would have been one. */
  | 'signup-closed'
  /** The provider sent no email address, or did not say that it is verified. */
  | 'email-not-verified'
  /** This first sign-in linked the provider to the person's password account; the next one signs in. */
  | 'linked'
  | 'failed'

export type RedirectResult =
  | { status: 'signed-in' }
  | { status: 'failed'; reason: RedirectFailure }
  /** Nothing to finish: the page was opened without a sign-in response. */
  | { status: 'none' }

/** The codes the pre sign-up trigger puts at the start of its message (backend/src/phishai/signin_link.py). */
export const TRIGGER_CODES = {
  PHISHAI_PASSWORD_ACCOUNT_EXISTS: 'password-account',
  PHISHAI_SIGN_UP_CLOSED: 'signup-closed',
  PHISHAI_EMAIL_NOT_VERIFIED: 'email-not-verified',
  PHISHAI_SIGN_IN_FAILED: 'failed',
} as const satisfies Record<string, RedirectFailure>
/**
 * What Cognito reports when a pre sign-up trigger linked the identity on its first sign-in
 * and then could not create the user it was about to create. The link is made; signing in
 * again goes straight to the linked account.
 */
const LINKED_MESSAGE = /already found an entry for username/i

/**
 * Sorts a provider or Cognito error into what the person is told. Unknown errors are
 * 'failed', never guessed to be something milder.
 */
export function classifyRedirectError(error: string | null, description: string | null): RedirectFailure {
  const text = `${error ?? ''} ${description ?? ''}`
  for (const [code, reason] of Object.entries(TRIGGER_CODES)) if (text.includes(code)) return reason
  if (LINKED_MESSAGE.test(text)) return 'linked'
  // Google answers a declined consent with access_denied, Apple with user_cancelled_authorize,
  // and Amplify reports a return without a code as "User cancelled OAuth flow."
  if (error === 'access_denied' || /cancel/i.test(text)) return 'cancelled'
  return 'failed'
}

export type RedirectParams = { code: string | null; error: string | null; errorDescription: string | null }

/** The sign-in response in a callback URL, or null when the URL is not the callback route. */
export function readRedirectParams(location: Pick<Location, 'pathname' | 'search'>): RedirectParams | null {
  if (location.pathname !== CALLBACK_PATH) return null
  const params = new URLSearchParams(location.search)
  return { code: params.get('code'), error: params.get('error'), errorDescription: params.get('error_description') }
}

/** True while the page is the callback of a sign-in that may succeed, so the header shows no "Sign in" flash. */
export function isFinishingRedirect(): boolean {
  // The build's render has no address, and no sign-in.
  if (typeof window === 'undefined') return false
  const params = readRedirectParams(window.location)
  return params !== null && params.code !== null && params.error === null
}

/**
 * A return address the router can navigate to: a path on this site, resolved the way the
 * browser resolves it. Browsers read a backslash as a slash, so '/\\evil.example' is the
 * cross origin URL '//evil.example'; comparing the resolved origin catches every such form. What resolves
 * to a path that starts with two slashes ('/a/..//evil.example') is a cross origin URL as well.
 */
export function sameSitePath(raw: string): string | null {
  if (!raw.startsWith('/')) return null
  let url: URL
  try {
    url = new URL(raw, window.location.origin)
  } catch {
    return null
  }
  if (url.pathname.startsWith('//')) return null
  return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : null
}
