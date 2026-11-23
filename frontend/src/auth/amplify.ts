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
import { AuthError, SESSION_ENDED_MESSAGE, isCognitoError, toAuthError, toTokenError } from './errors.ts'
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

    signUp: (email, password) =>
      mapErrors(async () => {
        const { nextStep } = await signUp({
          username: email,
          password,
          options: { userAttributes: { email } },
        })
        return nextStep.signUpStep === 'CONFIRM_SIGN_UP' ? 'confirm-sign-up' : 'done'
      }),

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
