import type { RedirectResult, SocialProvider } from './redirect.ts'

export type AuthUser = {
  userId: string
  email: string | null
}

export type SignInResult = 'signed-in' | 'confirm-sign-up'
export type SignUpResult = 'confirm-sign-up' | 'done'

/** What the app needs from an identity provider. Implemented with Amplify Auth for Cognito. */
export type AuthService = {
  getCurrentUser: () => Promise<AuthUser | null>
  signIn: (email: string, password: string) => Promise<SignInResult>
  signUp: (email: string, password: string) => Promise<SignUpResult>
  confirmSignUp: (email: string, code: string) => Promise<void>
  resendSignUpCode: (email: string) => Promise<void>
  resetPassword: (email: string) => Promise<void>
  confirmResetPassword: (email: string, code: string, newPassword: string) => Promise<void>
  signOut: () => Promise<void>
  /** Resolves the current access token, or rejects with an AuthError when signed out. */
  getAccessToken: () => Promise<string>
  /**
   * Leaves the site for the provider's sign-in page, through the Cognito domain. Resolves as the
   * browser navigates away; rejects with an AuthError if the redirect cannot start, or where the
   * environment does not offer the provider.
   */
  signInWithProvider: (provider: SocialProvider) => Promise<void>
  /** On the callback route: waits for Amplify to finish the sign-in and says how it ended. Idempotent. */
  completeSignInRedirect: () => Promise<RedirectResult>
}
