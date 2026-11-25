import { createContext, use } from 'react'
import type { SignupMode } from '../config/env.ts'

/** The environment's sign up mode from VITE_SIGNUP_MODE, validated by parseEnv. */
export const SignupModeContext = createContext<SignupMode | null>(null)

export function useSignupMode(): SignupMode {
  const mode = use(SignupModeContext)
  if (!mode) throw new Error('useSignupMode must be used inside AppProviders.')
  return mode
}

export const SIGN_UP_PATH = '/sign-up'
export const WAITLIST_PATH = '/waitlist'

/**
 * Where every "create an account" entry point leads. In waitlist mode the user pool
 * refuses sign up (infra/cognito.tf), so the entry points lead to the waitlist form; the
 * sign up route itself sends visitors there too, so no path reaches a form that would fail.
 */
export function signUpPath(mode: SignupMode): string {
  return mode === 'waitlist' ? WAITLIST_PATH : SIGN_UP_PATH
}
