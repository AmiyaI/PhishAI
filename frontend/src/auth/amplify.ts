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
import { AuthError, SESSION_ENDED_MESSAGE, SIGNUP_CLOSED_MESSAGE, isCognitoError, toAuthError, toTokenError } from './errors.ts'
import type { AuthService } from './service.ts'

async function mapErrors<T>(action: () => Promise<T>): Promise<T> {
  try {
    return await action()
  } catch (error) {
    throw toAuthError(error)
  }
}

export function createAmplifyAuth(config: AuthConfig): AuthService {
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: config.userPoolId,
        userPoolClientId: config.userPoolClientId,
        loginWith: { email: true },
        signUpVerificationMethod: 'code',
      },
    },
  })

  return {
    async getCurrentUser() {
      try {
        const user = await getCurrentUser()
        return { userId: user.userId, email: user.signInDetails?.loginId ?? null }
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

    signOut: () => mapErrors(() => signOut()),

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
