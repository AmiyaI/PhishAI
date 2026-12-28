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
  signOut,
  signUp,
} from 'aws-amplify/auth'
import type { AuthConfig } from '../config/env.ts'
import { AuthError, PROVIDER_NOT_OFFERED, SESSION_ENDED_MESSAGE, SIGNUP_CLOSED_MESSAGE, isCognitoError, toAuthError, toTokenError } from './errors.ts'
import type { RedirectSignIn } from './amplifyRedirect.ts'
import type { AuthService } from './service.ts'

async function mapErrors<T>(action: () => Promise<T>): Promise<T> {
  try {
    return await action()
  } catch (error) {
    throw toAuthError(error)
  }
}

/** The adapter, with the redirect sign-in (Google, Apple) where the environment offers it: its code is fetched only there. */
export async function loadAmplifyAuth(config: AuthConfig): Promise<AuthService> {
  if (config.social.status === 'invalid') {
    // Fail closed: no provider is offered, password sign in is unaffected. A production build refuses this.
    console.error(`Social sign-in is off: ${config.social.reason}`)
  }
  if (config.social.status !== 'on') return createAmplifyAuth(config)
  const { createRedirectSignIn } = await import('./amplifyRedirect.ts')
  return createAmplifyAuth(config, createRedirectSignIn(config.social))
}

/** `redirect` must be made before this configures Amplify, which is what finishes a sign-in in flight. */
export function createAmplifyAuth(config: AuthConfig, redirect: RedirectSignIn | null = null): AuthService {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
        loginWith: { email: true, ...(redirect && { oauth: redirect.oauth }) },
        signUpVerificationMethod: 'code',
      },
    },
  })

  return {
    async getCurrentUser() {
      try {
        const user = await getCurrentUser()
        // A Google or Apple sign-in has no login id; its email is in the ID token.
        const email = user.signInDetails?.loginId ?? (redirect ? await idTokenEmail() : null)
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

    signInWithProvider: (provider) =>
      mapErrors(async () => {
        if (!redirect) throw new AuthError('unsupported-step', PROVIDER_NOT_OFFERED)
        await redirect.start(provider)
      }),

    completeSignInRedirect: () => redirect?.finish() ?? Promise.resolve({ status: 'none' }),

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
