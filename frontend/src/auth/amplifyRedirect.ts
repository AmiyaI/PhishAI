// Signing in with Google or Apple through the Cognito domain, for amplify.ts, which fetches this
// only where the environment offers a provider. With amplify.ts the only module that talks to Amplify.
import { getCurrentUser, signInWithRedirect } from 'aws-amplify/auth'
import { Hub } from 'aws-amplify/utils'
import type { SocialSignInConfig } from '../config/env.ts'
import { AuthError, PROVIDER_NOT_OFFERED } from './errors.ts'
import { CALLBACK_PATH, OAUTH_SCOPES, SIGNED_OUT_PATH, classifyRedirectError, readRedirectParams, type RedirectResult, type SocialProvider } from './redirect.ts'

/** Amplify's provider names (signInWithRedirect maps 'Apple' to Cognito's SignInWithApple). */
const AMPLIFY_PROVIDERS = { google: 'Google', apple: 'Apple' } as const satisfies Record<SocialProvider, string>

/**
 * How long the callback waits for Amplify's verdict after the session read has settled.
 * Amplify releases waiting session reads just before it announces a failure, so the
 * announcement can trail the read by a moment.
 */
const VERDICT_GRACE_MS = 1500

type Verdict = { ok: true } | { ok: false; message: string }

/**
 * Listens for the end of a redirect sign-in. Must run before Amplify.configure: configuring
 * with OAuth is what makes Amplify finish a sign-in that is in flight (the listener that
 * signInWithRedirect's module installs), and it announces the result on the Hub once.
 */
function listenForVerdict(): Promise<Verdict> {
  return new Promise((resolve) => {
    const stop = Hub.listen('auth', ({ payload }) => {
      if (payload.event === 'signInWithRedirect') {
        stop()
        resolve({ ok: true })
      }
      if (payload.event === 'signInWithRedirect_failure') {
        stop()
        const { error } = payload.data
        resolve({ ok: false, message: error instanceof Error ? error.message : '' })
      }
    })
  })
}

const delay = (ms: number) =>
  new Promise<null>((resolve) => {
    setTimeout(() => {
      resolve(null)
    }, ms)
  })

export type RedirectSignIn = ReturnType<typeof createRedirectSignIn>

/** Call before Amplify is configured, and configure it with `oauth`. */
export function createRedirectSignIn(social: Extract<SocialSignInConfig, { status: 'on' }>) {
  // Read before configuring: Amplify rewrites the callback URL once it has the tokens.
  const landing = readRedirectParams(window.location)
  const verdict = listenForVerdict()
  const { origin } = window.location

  async function finishRedirect(): Promise<RedirectResult> {
    if (!landing) return { status: 'none' }
    // The provider or Cognito said no: Cognito puts the reason in the URL, and Amplify
    // announces nothing when no sign-in of this browser is in flight.
    if (landing.error) return { status: 'failed', reason: classifyRedirectError(landing.error, landing.errorDescription) }
    if (!landing.code) return { status: 'none' }

    // Amplify holds session reads until the code is exchanged, so this settles when it is done.
    const session = getCurrentUser().then(
      () => 'signed-in' as const,
      () => 'signed-out' as const,
    )
    const first = await Promise.race([verdict, session])
    const outcome = typeof first === 'string' ? await Promise.race([verdict, delay(VERDICT_GRACE_MS)]) : first
    if (outcome?.ok) return { status: 'signed-in' }
    if (outcome) return { status: 'failed', reason: classifyRedirectError(null, outcome.message) }
    // No announcement: a stale callback URL opened again. A session that exists is kept.
    return first === 'signed-in' ? { status: 'signed-in' } : { status: 'failed', reason: 'failed' }
  }

  /** The callback's outcome, decided once however often it is asked. */
  let result: Promise<RedirectResult> | null = null

  return {
    oauth: {
      domain: social.domain,
      scopes: [...OAUTH_SCOPES],
      // Exact URLs the app client allows (infra/cognito.tf), on this origin.
      redirectSignIn: [`${origin}${CALLBACK_PATH}`],
      redirectSignOut: [`${origin}${SIGNED_OUT_PATH}`],
      responseType: 'code' as const,
      providers: social.providers.map((provider) => AMPLIFY_PROVIDERS[provider]),
    },
    /** Only the provider's name leaves the site: where the person was going stays in the tab (features/social/returnPath.ts). */
    async start(provider: SocialProvider): Promise<void> {
      if (!social.providers.includes(provider)) throw new AuthError('unsupported-step', PROVIDER_NOT_OFFERED)
      await signInWithRedirect({ provider: AMPLIFY_PROVIDERS[provider] })
    },
    finish: (): Promise<RedirectResult> => (result ??= finishRedirect()),
  }
}
