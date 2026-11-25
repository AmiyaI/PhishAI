// The only module that talks to Amplify. Modular imports keep the bundle to Auth.
import { Amplify } from 'aws-amplify'
import {
  confirmResetPassword,
  confirmSignUp,
  fetchAuthSession,
  getCurrentUser,
  resendSignUpCode,
  resetPassword,
  signIn,
  signInWithRedirect,
  signOut,
  signUp,
} from 'aws-amplify/auth'
import { Hub } from 'aws-amplify/utils'
import type { AuthConfig } from '../config/env.ts'
import { AuthError, SESSION_ENDED_MESSAGE, SIGNUP_CLOSED_MESSAGE, isCognitoError, toAuthError, toTokenError } from './errors.ts'
import {
  CALLBACK_PATH,
  OAUTH_SCOPES,
  SIGNED_OUT_PATH,
  classifyRedirectError,
  readRedirectParams,
  sameSitePath,
  type RedirectResult,
  type SocialProvider,
} from './redirect.ts'
import type { AuthService } from './service.ts'

/** Amplify's provider names (signInWithRedirect maps 'Apple' to Cognito's SignInWithApple). */
const AMPLIFY_PROVIDERS = { google: 'Google', apple: 'Apple' } as const satisfies Record<SocialProvider, string>

/**
 * How long the callback waits for Amplify's verdict after the session read has settled.
 * Amplify releases waiting session reads just before it announces a failure, so the
 * announcement can trail the read by a moment.
 */
const VERDICT_GRACE_MS = 1500

type Verdict = { ok: true; customState: string | null } | { ok: false; message: string }

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : ''
}

/**
 * Listens for the end of a redirect sign-in. Must run before Amplify.configure: configuring
 * with OAuth is what makes Amplify finish a sign-in that is in flight (the listener that
 * signInWithRedirect's module installs), and it announces the result on the Hub once.
 */
function listenForVerdict(): Promise<Verdict> {
  return new Promise((resolve) => {
    let customState: string | null = null
    const stop = Hub.listen('auth', ({ payload }) => {
      if (payload.event === 'customOAuthState') customState = payload.data
      if (payload.event === 'signInWithRedirect') {
        stop()
        resolve({ ok: true, customState })
      }
      if (payload.event === 'signInWithRedirect_failure') {
        stop()
        resolve({ ok: false, message: errorText(payload.data.error) })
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

async function mapErrors<T>(action: () => Promise<T>): Promise<T> {
  try {
    return await action()
  } catch (error) {
    throw toAuthError(error)
  }
}

export function createAmplifyAuth(config: AuthConfig): AuthService {
  const social = config.social.status === 'on' ? config.social : null
  if (config.social.status === 'invalid') {
    // Fail closed: no social buttons, password sign in unaffected. A production build refuses this.
    console.error(`Social sign-in is off: ${config.social.reason}`)
  }

  // Read before configuring: Amplify rewrites the callback URL once it has the tokens.
  const landing = social ? readRedirectParams(window.location) : null
  const verdict = social ? listenForVerdict() : null
  const origin = window.location.origin

  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
        loginWith: {
          email: true,
          ...(social && {
            oauth: {
              domain: social.domain,
              scopes: [...OAUTH_SCOPES],
              // Exact URLs the app client allows (infra/cognito.tf), on this origin.
              redirectSignIn: [`${origin}${CALLBACK_PATH}`],
              redirectSignOut: [`${origin}${SIGNED_OUT_PATH}`],
              responseType: 'code' as const,
              providers: social.providers.map((provider) => AMPLIFY_PROVIDERS[provider]),
            },
          }),
        },
        signUpVerificationMethod: 'code',
      },
    },
  })

  /** The callback's outcome, decided once however often it is asked. */
  let redirectResult: Promise<RedirectResult> | null = null
  async function finishRedirect(): Promise<RedirectResult> {
    if (!landing || !verdict) return { status: 'none' }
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
    if (outcome?.ok) return { status: 'signed-in', returnTo: outcome.customState ? sameSitePath(outcome.customState) : null }
    if (outcome) return { status: 'failed', reason: classifyRedirectError(null, outcome.message) }
    // No announcement: a stale callback URL opened again. A session that exists is kept.
    return first === 'signed-in' ? { status: 'signed-in', returnTo: null } : { status: 'failed', reason: 'failed' }
  }

  return {
    async getCurrentUser() {
      try {
        const user = await getCurrentUser()
        // A Google or Apple sign-in has no login id; its email is in the ID token.
        const email = user.signInDetails?.loginId ?? (await idTokenEmail())
        return { userId: user.userId, email }
      } catch (error) {
        if (isCognitoError(error, 'UserUnAuthenticatedException')) return null
        throw toAuthError(error)
      }
    },

    async signIn(email, password) {
      try {
        const { isSignedIn, nextStep } = await signIn({ username: email, password })
        if (isSignedIn) return 'signed-in'
        if (nextStep.signInStep === 'CONFIRM_SIGN_UP') return 'confirm-sign-up'
        throw new AuthError('unsupported-step', 'This account needs a sign in step this site does not support yet.')
      } catch (error) {
        if (isCognitoError(error, 'UserNotConfirmedException')) return 'confirm-sign-up'
        if (isCognitoError(error, 'UserAlreadyAuthenticatedException')) return 'signed-in'
        throw toAuthError(error)
      }
    },

    async signUp(email, password) {
      try {
        const { nextStep } = await signUp({
          username: email,
          password,
          options: { userAttributes: { email } },
        })
        return nextStep.signUpStep === 'CONFIRM_SIGN_UP' ? 'confirm-sign-up' : 'done'
      } catch (error) {
        // A pool with self sign up disabled (AllowAdminCreateUserOnly, signup_mode waitlist)
        // refuses SignUp with NotAuthorizedException. The app client is public, with no
        // secret, so on SignUp nothing else raises it: mapped by operation and name, never
        // by Cognito's wording.
        if (isCognitoError(error, 'NotAuthorizedException')) {
          throw new AuthError('signup-closed', SIGNUP_CLOSED_MESSAGE, { cause: error })
        }
        throw toAuthError(error)
      }
    },

    confirmSignUp: (email, code) =>
      mapErrors(async () => {
        await confirmSignUp({ username: email, confirmationCode: code })
      }),

    resendSignUpCode: (email) =>
      mapErrors(async () => {
        await resendSignUpCode({ username: email })
      }),

    resetPassword: (email) =>
      mapErrors(async () => {
        await resetPassword({ username: email })
      }),

    confirmResetPassword: (email, code, newPassword) =>
      mapErrors(async () => {
        await confirmResetPassword({ username: email, confirmationCode: code, newPassword })
      }),

    // After a Google or Apple sign-in Amplify also ends the Cognito domain's session, by
    // sending the browser to its logout endpoint and back to SIGNED_OUT_PATH.
    signOut: () => mapErrors(() => signOut()),

    socialProviders: social?.providers ?? [],

    signInWithProvider: (provider, returnTo) =>
      mapErrors(async () => {
        if (!social?.providers.includes(provider)) {
          throw new AuthError('unsupported-step', 'That sign-in option is not available here.')
        }
        const path = returnTo === null ? null : sameSitePath(returnTo)
        await signInWithRedirect({ provider: AMPLIFY_PROVIDERS[provider], ...(path && { customState: path }) })
      }),

    completeSignInRedirect: () => (redirectResult ??= finishRedirect()),

    async getAccessToken() {
      let tokens
      try {
        // Refreshes the access token when it has expired.
        ;({ tokens } = await fetchAuthSession())
      } catch (error) {
        throw toTokenError(error)
      }
      if (!tokens?.accessToken) throw new AuthError('signed-out', SESSION_ENDED_MESSAGE)
      return tokens.accessToken.toString()
    },
  }
}

/** The email the ID token carries, for an account without a login id. Null if it cannot be read. */
async function idTokenEmail(): Promise<string | null> {
  try {
    const { tokens } = await fetchAuthSession()
    const email = tokens?.idToken?.payload['email']
    return typeof email === 'string' ? email : null
  } catch {
    return null
  }
}
