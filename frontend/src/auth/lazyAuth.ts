import { AuthError, NETWORK_MESSAGE } from './errors.ts'
import type { AuthService } from './service.ts'

/**
 * An AuthService whose implementation (Amplify, about 37 KB compressed) is fetched the
 * first time anything asks for it, instead of before the site's first render. Public
 * pages paint without waiting for it; the AuthProvider's first session read fetches it
 * right after, and the signed in pages wait in their loading state until that read is
 * done, as they always have.
 *
 * A failed fetch is a network failure (AuthError 'network'), so it never ends a session
 * by itself, and the next call tries again rather than keeping the failure.
 */
export function lazyAuthService(load: () => Promise<AuthService>): AuthService {
  let loading: Promise<AuthService> | null = null
  const service = (): Promise<AuthService> => {
    loading ??= load().catch((error: unknown) => {
      loading = null
      throw new AuthError('network', NETWORK_MESSAGE, { cause: error })
    })
    return loading
  }
  return {
    getCurrentUser: async () => (await service()).getCurrentUser(),
    signIn: async (email, password) => (await service()).signIn(email, password),
    signUp: async (email, password) => (await service()).signUp(email, password),
    confirmSignUp: async (email, code) => (await service()).confirmSignUp(email, code),
    resendSignUpCode: async (email) => (await service()).resendSignUpCode(email),
    resetPassword: async (email) => (await service()).resetPassword(email),
    confirmResetPassword: async (email, code, newPassword) => (await service()).confirmResetPassword(email, code, newPassword),
    signOut: async () => (await service()).signOut(),
    getAccessToken: async () => (await service()).getAccessToken(),
  }
}
