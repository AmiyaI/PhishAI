import { createContext, createElement, use, useCallback, useMemo, useState, type ReactNode } from 'react'
import type { SignupMode } from '../config/env.ts'

/** Which server said what: Cognito (sign up accepted or refused) or the API (the waitlist). */
export type SignupSource = 'cognito' | 'api'

/**
 * The environment's sign up mode as this page knows it right now.
 *
 * It starts as the build's VITE_SIGNUP_MODE, but a page can outlive the build that served
 * it: switching signup_mode applies the user pool and the function, then publishes a new
 * site (docs/architecture.md, Waitlist), so for minutes, and in any tab opened before, the
 * running build names the old mode. The servers' answers say the real one: Cognito
 * refusing SignUp means waitlist, the API answering `signup_open` means open (and a
 * successful sign up or join says the same of its own server). The page follows the
 * latest answer in place, so every entry point leads where the servers will accept the
 * visitor. While the two servers disagree (one has switched, the other not yet) the mode
 * is `switching`: the pages say so and offer a reload instead of sending the visitor back
 * and forth.
 */
export type LiveSignup = {
  mode: SignupMode
  /** Cognito and the API disagree: a switch of signup_mode is being deployed. */
  switching: boolean
  /** Cognito refused sign up on this page, so the visitor is told sign up is closed. */
  closedByServer: boolean
  observe: (source: SignupSource, mode: SignupMode) => void
}

export const SignupModeContext = createContext<LiveSignup | null>(null)

type Observed = Partial<Record<SignupSource, SignupMode>>

export function SignupModeProvider({ build, children }: { build: SignupMode; children: ReactNode }) {
  const [state, setState] = useState<{ mode: SignupMode; observed: Observed }>({ mode: build, observed: {} })
  const observe = useCallback((source: SignupSource, mode: SignupMode) => {
    setState((current) =>
      current.mode === mode && current.observed[source] === mode ? current : { mode, observed: { ...current.observed, [source]: mode } },
    )
  }, [])
  const value = useMemo<LiveSignup>(() => {
    const { cognito, api } = state.observed
    return {
      mode: state.mode,
      switching: cognito !== undefined && api !== undefined && cognito !== api,
      closedByServer: cognito === 'waitlist',
      observe,
    }
  }, [state, observe])
  return createElement(SignupModeContext, { value }, children)
}

export function useLiveSignup(): LiveSignup {
  const live = use(SignupModeContext)
  if (!live) throw new Error('useSignupMode must be used inside AppProviders.')
  return live
}

/** The sign up mode every entry point follows: the build's, until a server says otherwise. */
export function useSignupMode(): SignupMode {
  return useLiveSignup().mode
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
