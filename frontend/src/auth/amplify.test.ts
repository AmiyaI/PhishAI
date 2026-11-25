import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { AuthConfig } from '../config/env.ts'
import { AuthError } from './errors.ts'

const amplify = vi.hoisted(() => ({
  configure: vi.fn(),
  signIn: vi.fn(),
  signUp: vi.fn(),
  confirmSignUp: vi.fn(),
  resendSignUpCode: vi.fn(),
  resetPassword: vi.fn(),
  confirmResetPassword: vi.fn(),
  signOut: vi.fn(),
  getCurrentUser: vi.fn(),
  fetchAuthSession: vi.fn(),
  signInWithRedirect: vi.fn(),
}))

/** Amplify's Hub: the test plays Amplify's announcements to the listeners the adapter adds. */
const hub = vi.hoisted(() => {
  type Listener = (capsule: { payload: { event: string; data?: unknown } }) => void
  const listeners = new Set<Listener>()
  return {
    listeners,
    listen: vi.fn((_channel: string, listener: Listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    }),
    emit(event: string, data?: unknown) {
      for (const listener of [...listeners]) listener({ payload: { event, data } })
    },
  }
})

vi.mock('aws-amplify', () => ({ Amplify: { configure: amplify.configure } }))
vi.mock('aws-amplify/auth', () => amplify)
vi.mock('aws-amplify/utils', () => ({ Hub: { listen: hub.listen } }))

const { createAmplifyAuth } = await import('./amplify.ts')

const config: AuthConfig = { userPoolId: 'us-east-1_AbC123xyz', userPoolClientId: 'client123', region: 'us-east-1', social: { status: 'off' } }

function cognitoError(name: string, message = name) {
  return Object.assign(new Error(message), { name })
}

beforeEach(() => {
  for (const fn of Object.values(amplify)) fn.mockReset()
  hub.listen.mockClear()
  hub.listeners.clear()
  window.history.replaceState(null, '', '/')
})

describe('createAmplifyAuth', () => {
  it('configures Amplify for email sign in with the user pool', () => {
    createAmplifyAuth(config)
    expect(amplify.configure).toHaveBeenCalledWith({
      Auth: {
        Cognito: {
          userPoolId: 'us-east-1_AbC123xyz',
          userPoolClientId: 'client123',
          loginWith: { email: true },
          signUpVerificationMethod: 'code',
        },
      },
    })
  })

  it('signs in and reports when the account still needs confirming', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signIn.mockResolvedValueOnce({ isSignedIn: true, nextStep: { signInStep: 'DONE' } })
    await expect(auth.signIn('dana@example.com', 'Correct horse 1!')).resolves.toBe('signed-in')
    expect(amplify.signIn).toHaveBeenCalledWith({ username: 'dana@example.com', password: 'Correct horse 1!' })

    amplify.signIn.mockResolvedValueOnce({ isSignedIn: false, nextStep: { signInStep: 'CONFIRM_SIGN_UP' } })
    await expect(auth.signIn('dana@example.com', 'Correct horse 1!')).resolves.toBe('confirm-sign-up')
  })

  it('refuses sign in steps this app does not support', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signIn.mockResolvedValueOnce({
      isSignedIn: false,
      nextStep: { signInStep: 'CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED' },
    })
    await expect(auth.signIn('dana@example.com', 'pw')).rejects.toMatchObject({ code: 'unsupported-step' })
  })

  it('maps Cognito errors to calm, specific messages', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signIn.mockRejectedValueOnce(cognitoError('NotAuthorizedException', 'Incorrect username or password.'))
    const error = await auth.signIn('dana@example.com', 'wrong').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(AuthError)
    expect(error).toMatchObject({ code: 'invalid-credentials', message: 'Email or password is incorrect.' })

    amplify.signIn.mockRejectedValueOnce(cognitoError('UserNotConfirmedException'))
    await expect(auth.signIn('dana@example.com', 'pw')).resolves.toBe('confirm-sign-up')
  })

  it('treats an existing session as signed in', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signIn.mockRejectedValueOnce(cognitoError('UserAlreadyAuthenticatedException'))
    await expect(auth.signIn('dana@example.com', 'pw')).resolves.toBe('signed-in')
  })

  it('signs up with the email as username and attribute', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signUp.mockResolvedValueOnce({ isSignUpComplete: false, nextStep: { signUpStep: 'CONFIRM_SIGN_UP' } })
    await expect(auth.signUp('dana@example.com', 'Correct horse 1!')).resolves.toBe('confirm-sign-up')
    expect(amplify.signUp).toHaveBeenCalledWith({
      username: 'dana@example.com',
      password: 'Correct horse 1!',
      options: { userAttributes: { email: 'dana@example.com' } },
    })

    amplify.signUp.mockRejectedValueOnce(cognitoError('UsernameExistsException'))
    await expect(auth.signUp('dana@example.com', 'pw')).rejects.toMatchObject({ code: 'account-exists' })
  })

  it('reads a SignUp refused as not authorized as sign up being closed, whatever the message says', async () => {
    // A user pool with self sign up disabled (signup_mode waitlist, AllowAdminCreateUserOnly)
    // refuses SignUp with NotAuthorizedException. The app client is public (no secret), so
    // on SignUp that exception has no other cause: map it by operation, not by its text.
    const auth = createAmplifyAuth(config)
    for (const message of ['SignUp is not permitted for this user pool', 'some other wording']) {
      amplify.signUp.mockRejectedValueOnce(cognitoError('NotAuthorizedException', message))
      await expect(auth.signUp('dana@example.com', 'Correct horse 1!')).rejects.toMatchObject({
        code: 'signup-closed',
        message: 'Sign up is closed right now. Join the waitlist instead.',
      })
    }
    // On sign in the same exception still means a wrong email or password.
    amplify.signIn.mockRejectedValueOnce(cognitoError('NotAuthorizedException'))
    await expect(auth.signIn('dana@example.com', 'wrong')).rejects.toMatchObject({ code: 'invalid-credentials' })
  })

  it('passes Cognito password policy messages through', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signUp.mockRejectedValueOnce(
      cognitoError('InvalidPasswordException', 'Password did not conform with policy: Password must have symbol characters'),
    )
    await expect(auth.signUp('dana@example.com', 'weakpass')).rejects.toMatchObject({
      code: 'invalid-password',
      message: 'Password must have symbol characters.',
    })
  })

  it('confirms sign up, resends the code, and resets a password', async () => {
    const auth = createAmplifyAuth(config)
    amplify.confirmSignUp.mockResolvedValueOnce({ isSignUpComplete: true })
    await auth.confirmSignUp('dana@example.com', '123456')
    expect(amplify.confirmSignUp).toHaveBeenCalledWith({ username: 'dana@example.com', confirmationCode: '123456' })

    amplify.resendSignUpCode.mockResolvedValueOnce({})
    await auth.resendSignUpCode('dana@example.com')
    expect(amplify.resendSignUpCode).toHaveBeenCalledWith({ username: 'dana@example.com' })

    amplify.resetPassword.mockResolvedValueOnce({ nextStep: { resetPasswordStep: 'CONFIRM_RESET_PASSWORD_WITH_CODE' } })
    await auth.resetPassword('dana@example.com')
    expect(amplify.resetPassword).toHaveBeenCalledWith({ username: 'dana@example.com' })

    amplify.confirmResetPassword.mockResolvedValueOnce(undefined)
    await auth.confirmResetPassword('dana@example.com', '654321', 'New horse 2!')
    expect(amplify.confirmResetPassword).toHaveBeenCalledWith({
      username: 'dana@example.com',
      confirmationCode: '654321',
      newPassword: 'New horse 2!',
    })

    amplify.confirmSignUp.mockRejectedValueOnce(cognitoError('CodeMismatchException'))
    await expect(auth.confirmSignUp('dana@example.com', '000000')).rejects.toMatchObject({ code: 'wrong-code' })
  })

  it('reads the current user and returns null when nobody is signed in', async () => {
    const auth = createAmplifyAuth(config)
    amplify.getCurrentUser.mockResolvedValueOnce({
      userId: 'sub-1',
      username: 'sub-1',
      signInDetails: { loginId: 'dana@example.com' },
    })
    await expect(auth.getCurrentUser()).resolves.toEqual({ userId: 'sub-1', email: 'dana@example.com' })

    amplify.getCurrentUser.mockRejectedValueOnce(cognitoError('UserUnAuthenticatedException'))
    await expect(auth.getCurrentUser()).resolves.toBeNull()
  })

  it('fails loudly on unexpected errors while reading the user', async () => {
    const auth = createAmplifyAuth(config)
    amplify.getCurrentUser.mockRejectedValueOnce(cognitoError('NetworkError'))
    await expect(auth.getCurrentUser()).rejects.toBeInstanceOf(AuthError)
  })

  it('returns the access token, and fails when the session has none', async () => {
    const auth = createAmplifyAuth(config)
    amplify.fetchAuthSession.mockResolvedValueOnce({ tokens: { accessToken: { toString: () => 'jwt-access' } } })
    await expect(auth.getAccessToken()).resolves.toBe('jwt-access')

    amplify.fetchAuthSession.mockResolvedValueOnce({ tokens: undefined })
    await expect(auth.getAccessToken()).rejects.toMatchObject({ code: 'signed-out' })
  })

  it('treats a session Cognito will no longer refresh as ended, not as a wrong password', async () => {
    const auth = createAmplifyAuth(config)
    amplify.fetchAuthSession.mockRejectedValueOnce(cognitoError('NotAuthorizedException', 'Refresh Token has expired'))
    await expect(auth.getAccessToken()).rejects.toMatchObject({
      code: 'signed-out',
      message: 'Your session has ended. Sign in again.',
    })

    amplify.fetchAuthSession.mockRejectedValueOnce(cognitoError('SomethingUnexpectedException'))
    await expect(auth.getAccessToken()).rejects.toMatchObject({ code: 'signed-out' })
  })

  it('keeps the session when the token refresh fails for a transient reason', async () => {
    const auth = createAmplifyAuth(config)
    amplify.fetchAuthSession.mockRejectedValueOnce(cognitoError('NetworkError', 'Failed to fetch'))
    await expect(auth.getAccessToken()).rejects.toMatchObject({ code: 'network' })

    amplify.fetchAuthSession.mockRejectedValueOnce(cognitoError('TooManyRequestsException'))
    await expect(auth.getAccessToken()).rejects.toMatchObject({ code: 'too-many-attempts' })
  })

  it('signs out', async () => {
    const auth = createAmplifyAuth(config)
    amplify.signOut.mockResolvedValueOnce(undefined)
    await auth.signOut()
    expect(amplify.signOut).toHaveBeenCalledOnce()
  })
})

describe('social sign-in', () => {
  const DOMAIN = 'phishai-dev-signin.auth.us-east-1.amazoncognito.com'
  const social: AuthConfig = { ...config, social: { status: 'on', domain: DOMAIN, providers: ['google', 'apple'] } }
  const signedIn = { userId: 'sub-1', username: 'Google_1' }

  it('adds the Cognito domain, the scopes the authorizer needs and this origin\'s exact URLs', () => {
    const auth = createAmplifyAuth(social)
    expect(amplify.configure).toHaveBeenCalledWith({
      Auth: {
        Cognito: {
          userPoolId: 'us-east-1_AbC123xyz',
          userPoolClientId: 'client123',
          loginWith: {
            email: true,
            oauth: {
              domain: DOMAIN,
              scopes: ['openid', 'email', 'aws.cognito.signin.user.admin'],
              redirectSignIn: [`${window.location.origin}/auth/callback`],
              redirectSignOut: [`${window.location.origin}/`],
              responseType: 'code',
              providers: ['Google', 'Apple'],
            },
          },
          signUpVerificationMethod: 'code',
        },
      },
    })
    expect(auth.socialProviders).toEqual(['google', 'apple'])
  })

  it('listens for the result before configuring, so an in flight sign-in is never missed', () => {
    window.history.replaceState(null, '', '/auth/callback?code=abc&state=xyz')
    createAmplifyAuth(social)
    expect(hub.listen.mock.invocationCallOrder[0]).toBeLessThan(amplify.configure.mock.invocationCallOrder[0] ?? 0)
  })

  it('without social sign-in configures no OAuth and offers no provider', async () => {
    const auth = createAmplifyAuth(config)
    expect(auth.socialProviders).toEqual([])
    expect(hub.listen).not.toHaveBeenCalled()
    await expect(auth.signInWithProvider('google', null)).rejects.toMatchObject({ code: 'unsupported-step' })
    expect(amplify.signInWithRedirect).not.toHaveBeenCalled()
    await expect(auth.completeSignInRedirect()).resolves.toEqual({ status: 'none' })
  })

  it('an invalid setting offers nothing and says why, and password sign in still works', async () => {
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    const auth = createAmplifyAuth({ ...config, social: { status: 'invalid', reason: 'VITE_SOCIAL_SIGN_IN may name only google and apple.' } })
    expect(error).toHaveBeenCalledWith(expect.stringContaining('Social sign-in is off'))
    expect(auth.socialProviders).toEqual([])
    amplify.signIn.mockResolvedValueOnce({ isSignedIn: true, nextStep: { signInStep: 'DONE' } })
    await expect(auth.signIn('dana@example.com', 'Correct horse 1!')).resolves.toBe('signed-in')
  })

  it('starts the redirect with the provider and a same site return path only', async () => {
    const auth = createAmplifyAuth(social)
    amplify.signInWithRedirect.mockResolvedValue(undefined)
    await auth.signInWithProvider('google', '/app/progress')
    expect(amplify.signInWithRedirect).toHaveBeenLastCalledWith({ provider: 'Google', customState: '/app/progress' })
    await auth.signInWithProvider('apple', '//evil.example/x')
    expect(amplify.signInWithRedirect).toHaveBeenLastCalledWith({ provider: 'Apple' })
    await auth.signInWithProvider('apple', null)
    expect(amplify.signInWithRedirect).toHaveBeenLastCalledWith({ provider: 'Apple' })
  })

  it('refuses a provider this environment does not offer', async () => {
    const auth = createAmplifyAuth({ ...config, social: { status: 'on', domain: DOMAIN, providers: ['google'] } })
    await expect(auth.signInWithProvider('apple', null)).rejects.toMatchObject({ code: 'unsupported-step' })
    expect(amplify.signInWithRedirect).not.toHaveBeenCalled()
  })

  it('finishes a sign-in Amplify completes, returning where the person was going', async () => {
    window.history.replaceState(null, '', '/auth/callback?code=abc&state=xyz')
    let release: () => void = () => undefined
    amplify.getCurrentUser.mockReturnValue(
      new Promise((resolve) => {
        release = () => {
          resolve(signedIn)
        }
      }),
    )
    const auth = createAmplifyAuth(social)
    const result = auth.completeSignInRedirect()
    hub.emit('customOAuthState', '/app/progress')
    hub.emit('signInWithRedirect')
    release()
    await expect(result).resolves.toEqual({ status: 'signed-in', returnTo: '/app/progress' })
    // Asked again (React's strict mode runs effects twice): the same answer, decided once.
    await expect(auth.completeSignInRedirect()).resolves.toEqual({ status: 'signed-in', returnTo: '/app/progress' })
  })

  it('never returns to another site, whatever the state carried', async () => {
    window.history.replaceState(null, '', '/auth/callback?code=abc&state=xyz')
    amplify.getCurrentUser.mockReturnValue(new Promise(() => undefined))
    const auth = createAmplifyAuth(social)
    const result = auth.completeSignInRedirect()
    hub.emit('customOAuthState', 'https://evil.example/')
    hub.emit('signInWithRedirect')
    await expect(result).resolves.toEqual({ status: 'signed-in', returnTo: null })
  })

  it('reports the trigger\'s refusal, the link and a cancellation as Amplify announces them', async () => {
    for (const [message, reason] of [
      ['PreSignUp failed with error PHISHAI_PASSWORD_ACCOUNT_EXISTS: This email already has a PhishAI account.', 'password-account'],
      ['Already found an entry for username Google_1', 'linked'],
      ['User cancelled OAuth flow.', 'cancelled'],
    ] as const) {
      hub.listeners.clear()
      window.history.replaceState(null, '', '/auth/callback?code=abc&state=xyz')
      amplify.getCurrentUser.mockRejectedValue(cognitoError('UserUnAuthenticatedException'))
      const auth = createAmplifyAuth(social)
      const result = auth.completeSignInRedirect()
      // Amplify releases the session read first and announces the failure a moment later.
      await Promise.resolve()
      hub.emit('signInWithRedirect_failure', { error: new Error(message) })
      await expect(result).resolves.toEqual({ status: 'failed', reason })
    }
  })

  it('reads an error Cognito put in the callback URL without waiting for Amplify', async () => {
    window.history.replaceState(null, '', '/auth/callback?error=access_denied&error_description=denied')
    const auth = createAmplifyAuth(social)
    await expect(auth.completeSignInRedirect()).resolves.toEqual({ status: 'failed', reason: 'cancelled' })
    expect(amplify.getCurrentUser).not.toHaveBeenCalled()
  })

  it('has nothing to finish off the callback route or without a code', async () => {
    window.history.replaceState(null, '', '/auth/callback')
    await expect(createAmplifyAuth(social).completeSignInRedirect()).resolves.toEqual({ status: 'none' })
    window.history.replaceState(null, '', '/sign-in?code=abc')
    await expect(createAmplifyAuth(social).completeSignInRedirect()).resolves.toEqual({ status: 'none' })
  })

  it('treats a callback opened again as signed in only if a session exists', async () => {
    vi.useFakeTimers()
    try {
      window.history.replaceState(null, '', '/auth/callback?code=used&state=old')
      amplify.getCurrentUser.mockResolvedValueOnce(signedIn)
      const kept = createAmplifyAuth(social).completeSignInRedirect()
      await vi.advanceTimersByTimeAsync(2000)
      await expect(kept).resolves.toEqual({ status: 'signed-in', returnTo: null })

      hub.listeners.clear()
      amplify.getCurrentUser.mockRejectedValueOnce(cognitoError('UserUnAuthenticatedException'))
      const none = createAmplifyAuth(social).completeSignInRedirect()
      await vi.advanceTimersByTimeAsync(2000)
      await expect(none).resolves.toEqual({ status: 'failed', reason: 'failed' })
    } finally {
      vi.useRealTimers()
    }
  })

  it('reads the email of a federated account from its ID token', async () => {
    const auth = createAmplifyAuth(social)
    amplify.getCurrentUser.mockResolvedValueOnce({ userId: 'sub-1', username: 'Google_1' })
    amplify.fetchAuthSession.mockResolvedValueOnce({ tokens: { idToken: { payload: { email: 'dana@gmail.com' } } } })
    await expect(auth.getCurrentUser()).resolves.toEqual({ userId: 'sub-1', email: 'dana@gmail.com' })
  })
})
