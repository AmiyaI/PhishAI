import { afterEach, describe, expect, it } from 'vitest'
import { CALLBACK_PATH, classifyRedirectError, isFinishingRedirect, readRedirectParams, sameSitePath } from './redirect.ts'

describe('classifyRedirectError', () => {
  it.each([
    // What the pre sign-up trigger raises, as Cognito wraps it.
    [
      'invalid_request',
      'PreSignUp failed with error PHISHAI_PASSWORD_ACCOUNT_EXISTS: This email already has a PhishAI account that signs in with a password.',
      'password-account',
    ],
    ['invalid_request', 'PreSignUp failed with error PHISHAI_SIGN_UP_CLOSED: PhishAI is not taking new accounts right now.', 'signup-closed'],
    ['invalid_request', 'PreSignUp failed with error PHISHAI_EMAIL_NOT_VERIFIED: The provider did not confirm this email address.', 'email-not-verified'],
    // Cognito after the trigger linked the identity on this first sign-in.
    ['invalid_request', 'Already found an entry for username Google_1234567890 ', 'linked'],
    ['invalid_request', 'PreSignUp failed with error Already found an entry for username google_1.', 'linked'],
    // Declined consent at Google, cancelled at Apple, and back without a code (Amplify).
    ['access_denied', null, 'cancelled'],
    ['invalid_request', 'user_cancelled_authorize', 'cancelled'],
    [null, 'User cancelled OAuth flow.', 'cancelled'],
    // Anything else is a failure, never guessed to be milder.
    ['server_error', 'Google Error - 400 invalid_client', 'failed'],
    ['invalid_request', 'PreSignUp failed with error PHISHAI_SIGN_IN_FAILED: Sign in could not be completed.', 'failed'],
    [null, null, 'failed'],
  ])('%s / %s is %s', (error, description, expected) => {
    expect(classifyRedirectError(error, description)).toBe(expected)
  })
})

describe('readRedirectParams', () => {
  it('reads the code or the error on the callback route only', () => {
    expect(readRedirectParams({ pathname: CALLBACK_PATH, search: '?code=abc&state=xyz' })).toEqual({ code: 'abc', error: null, errorDescription: null })
    expect(readRedirectParams({ pathname: CALLBACK_PATH, search: '?error=access_denied&error_description=denied' })).toEqual({
      code: null,
      error: 'access_denied',
      errorDescription: 'denied',
    })
    expect(readRedirectParams({ pathname: '/sign-in', search: '?code=abc' })).toBeNull()
  })
})

describe('isFinishingRedirect', () => {
  afterEach(() => {
    window.history.replaceState(null, '', '/')
  })

  it('is true only on a callback that carries a code and no error', () => {
    window.history.replaceState(null, '', `${CALLBACK_PATH}?code=abc&state=xyz`)
    expect(isFinishingRedirect()).toBe(true)
    window.history.replaceState(null, '', `${CALLBACK_PATH}?error=access_denied`)
    expect(isFinishingRedirect()).toBe(false)
    window.history.replaceState(null, '', '/sign-in?code=abc')
    expect(isFinishingRedirect()).toBe(false)
  })
})

describe('sameSitePath', () => {
  it.each([
    ['/app/progress', '/app/progress'],
    ['/app/train?round=1#top', '/app/train?round=1#top'],
    ['//evil.example/app', null],
    ['/\\evil.example', null],
    ['https://evil.example/', null],
    ['app/train', null],
    ['/a/..//evil.example', null],
  ])('%s is %s', (raw, expected) => {
    expect(sameSitePath(raw)).toBe(expected)
  })
})
