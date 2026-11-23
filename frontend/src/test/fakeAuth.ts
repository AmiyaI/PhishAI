import { vi } from 'vitest'
import { AuthError } from '../auth/errors.ts'
import type { AuthService, AuthUser, SignInResult, SignUpResult } from '../auth/service.ts'
import { TEST_ACCESS_TOKEN } from './server.ts'

export const TEST_USER: AuthUser = { userId: 'sub-test', email: 'dana@example.com' }

/** An in memory AuthService whose methods are spies tests can override. */
export function createFakeAuth({ signedIn = false } = {}) {
  let user: AuthUser | null = signedIn ? TEST_USER : null

  const service = {
    getCurrentUser: vi.fn(() => Promise.resolve(user)),
    signIn: vi.fn((): Promise<SignInResult> => {
      user = TEST_USER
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
      user ? Promise.resolve(TEST_ACCESS_TOKEN) : Promise.reject(new AuthError('signed-out', 'Signed out.')),
    ),
  } satisfies AuthService

  return service
}

export type FakeAuth = ReturnType<typeof createFakeAuth>
