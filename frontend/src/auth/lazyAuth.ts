import { AuthError, LOAD_FAILED_MESSAGE } from './errors.ts'
import type { SocialProvider } from './redirect.ts'
import type { AuthService } from './service.ts'

/**
 * An AuthService whose implementation (Amplify, about 37 KB compressed) is fetched the
 * first time anything asks for it, instead of before the site's first render. Public
 * pages paint without waiting for it; the AuthProvider's first session read fetches it
 * right after, and the signed in pages wait in their loading state until that read is
 * done, as they always have.
 *
 * A failed fetch is reported as AuthError 'load-failed', which is not a failure of the
 * sign in service and ends no session: nothing stored is touched, so after a reload the
 * same session is read. The failure is kept for the life of the page, because the browser
 * caches a failed module fetch and a retry would ask the same URL and fail the same way;
 * the app offers a reload instead (AuthLoadFailed).
 */
export function lazyAuthService(load: () => Promise<AuthService>, socialProviders: readonly SocialProvider[] = []): AuthService {
  let loading: Promise<AuthService> | null = null
  const service = (): Promise<AuthService> => {
    loading ??= load().catch((error: unknown) => {
      throw new AuthError('load-failed', LOAD_FAILED_MESSAGE, { cause: error })
    })
    // Each caller gets its own error object, so one handler cannot change another's.
    return loading.catch((error: unknown) => {
      throw new AuthError('load-failed', LOAD_FAILED_MESSAGE, { cause: error })
    })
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
    socialProviders,
    signInWithProvider: async (provider, returnTo) => (await service()).signInWithProvider(provider, returnTo),
    completeSignInRedirect: async () => (await service()).completeSignInRedirect(),
  }
}
