import { vi } from 'vitest'
import { AuthError } from '../auth/errors.ts'
import type { RedirectResult, SocialProvider } from '../auth/redirect.ts'
import type { AuthService, AuthUser, SignInResult, SignUpResult } from '../auth/service.ts'
import { TEST_ACCESS_TOKEN, TEST_USER_ID, testAccessToken } from './server.ts'

export const TEST_USER: AuthUser = { userId: TEST_USER_ID, email: 'dana@example.com' }

/**
 * The access token the fake hands out for a user, carrying the user in `sub` as Cognito's
 * does. TEST_USER gets the token the default API mocks accept; anyone else gets a token of
 * their own, so a test can tell two accounts apart by the Authorization header (callerOf).
 */
export function accessTokenFor(user: AuthUser): string {
  return user.userId === TEST_USER.userId ? TEST_ACCESS_TOKEN : testAccessToken(user.userId)
}

/** The account signing in with an email: TEST_USER for its own email, a distinct user otherwise. */
function userFor(email: string): AuthUser {
  return email === TEST_USER.email ? TEST_USER : { userId: `sub-${email}`, email }
}

/** An in memory AuthService whose methods are spies tests can override. */
export function createFakeAuth({
  signedIn = false,
  socialProviders = [] as readonly SocialProvider[],
}: { signedIn?: boolean; socialProviders?: readonly SocialProvider[] } = {}) {
  let user: AuthUser | null = signedIn ? TEST_USER : null

  const service = {
    getCurrentUser: vi.fn(() => Promise.resolve(user)),
    signIn: vi.fn((email: string): Promise<SignInResult> => {
      user = userFor(email)
      return Promise.resolve('signed-in')
    }),
    signUp: vi.fn((): Promise<SignUpResult> => Promise.resolve('confirm-sign-up')),
    confirmSignUp: vi.fn(() => Promise.resolve()),
    resendSignUpCode: vi.fn(() => Promise.resolve()),
    resetPassword: vi.fn(() => Promise.resolve()),
    confirmResetPassword: vi.fn(() => Promise.resolve()),
    signOut: vi.fn(() => {
      user = null
      return Promise.resolve()
    }),
    getAccessToken: vi.fn(() =>
      user ? Promise.resolve(accessTokenFor(user)) : Promise.reject(new AuthError('signed-out', 'Signed out.')),
    ),
    socialProviders,
    // The browser would leave for the provider here; tests assert the call.
    signInWithProvider: vi.fn<(provider: SocialProvider, returnTo: string | null) => Promise<void>>(() => Promise.resolve()),
    completeSignInRedirect: vi.fn((): Promise<RedirectResult> => Promise.resolve({ status: 'none' })),
  } satisfies AuthService

  return Object.assign(service, {
    /**
     * Changes who the shared storage says is signed in, as another browser tab
     * would: this tab hears nothing until it re-reads the session.
     */
    switchUser: (next: AuthUser | null) => {
      user = next
    },
  })
}

export type FakeAuth = ReturnType<typeof createFakeAuth>
