import { useEffect, useState } from 'react'
import { Link, Navigate } from 'react-router'
import type { RedirectFailure, RedirectResult } from '../../auth/redirect.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { Message } from '../../components/Message.tsx'
import { PageLoading } from '../../routing/PageLoading.tsx'
import { SIGN_UP_PATH, WAITLIST_PATH, useLiveSignup } from '../../site/signupMode.ts'
import { useSocialFeature } from '../../site/socialFeature.ts'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { AuthCard } from '../auth/AuthCard.tsx'
import { AuthLoadFailed } from '../auth/AuthLoadFailed.tsx'
import { AuthUnavailable } from '../auth/AuthUnavailable.tsx'
import type { AuthRouteState } from '../auth/routeState.ts'
import { waitlistEntry } from '../waitlist/content.ts'
import { ProviderButtons } from './SocialSignIn.tsx'
import { returnPath, rememberReturnPath } from './returnPath.ts'
import { named } from './words.ts'

const HOME = '/app'

function Waiting() {
  return (
    <>
      <title>Signing you in · PhishAI</title>
      <PageLoading label="Signing you in" />
    </>
  )
}

/** What to offer first: the provider again, the password, or the waitlist. */
type Next = 'provider' | 'password' | 'waitlist'
type Copy = { title: string; description: string; message: string | null; tone: 'error' | 'success'; next: Next }

/** What the person is told for each way a redirect sign-in can end without signing in. */
function copyFor(reason: RedirectFailure, provider: string): Copy {
  switch (reason) {
    case 'cancelled':
      return { title: 'Sign in was cancelled', description: 'Nothing was changed. Choose how you want to sign in.', message: null, tone: 'error', next: 'provider' }
    case 'password-account':
      return {
        title: 'Sign in with your password',
        description: 'Your progress is on the account you already have.',
        message:
          'This email already has a PhishAI account that signs in with a password, and we could not confirm it is the same person. Sign in with your email and password instead.',
        tone: 'error',
        next: 'password',
      }
    case 'signup-closed':
      return {
        title: 'Accounts are not open yet',
        description: 'No account was made.',
        message: `There is no PhishAI account for that ${provider} account, and new accounts are closed right now. Join the waitlist to hear when they open.`,
        tone: 'error',
        next: 'waitlist',
      }
    case 'email-not-verified':
      return {
        title: 'We need a checked email address',
        description: 'No account was made.',
        message: `${provider} did not confirm the email address of that account. Confirm it with ${provider} first, or use your email here.`,
        tone: 'error',
        next: 'password',
      }
    case 'linked':
      return {
        title: 'One more step',
        description: 'Your progress stays on your existing account.',
        message: 'This sign-in is now connected to your PhishAI account. Continue once more to finish signing in.',
        tone: 'success',
        next: 'provider',
      }
    case 'failed':
      return {
        title: 'Sign in did not finish',
        description: 'Nothing was changed.',
        message: 'Signing in that way did not work. Try again, or sign in with your email and password.',
        tone: 'error',
        next: 'provider',
      }
  }
}

/**
 * Where Cognito sends the browser back after Google or Apple (CALLBACK_PATH). Amplify
 * exchanges the code (with PKCE and the state it stored when the redirect began) as it
 * loads; this page waits for that, then goes where the person was headed, or says plainly
 * why it could not sign them in. It shows a loading state, never the signed out pages, while
 * it waits.
 *
 * Where they were headed is what the tab remembered as they left (returnPath.ts), or else an
 * invitation this tab still has, which is how a person who made an account finds it again. It
 * holds however the sign-in ended: every way on from here leads there.
 */
export function AuthCallbackPage() {
  const { state, service, refresh } = useAuth()
  const { mode, observe } = useLiveSignup()
  const social = useSocialFeature()
  const team = useTeamFeature()
  const [result, setResult] = useState<RedirectResult | null>(null)
  const [headed] = useState(() => returnPath() ?? team?.waitingPath() ?? null)
  useEffect(() => {
    if (!service) return
    let live = true
    service
      .completeSignInRedirect()
      .then(async (outcome) => {
        // Read the new session before going on, so the signed in pages see it at once.
        if (outcome.status === 'signed-in') await refresh()
        return outcome
      })
      .then(
        (outcome) => {
          if (!live) return
          if (outcome.status === 'signed-in') rememberReturnPath(null)
          // Cognito's answer can hold the provider's identifier of the person: out of the address and the history.
          if (outcome.status === 'failed') window.history.replaceState(window.history.state, '', window.location.pathname)
          // The pool takes no new accounts: every "create an account" on this page leads to the waitlist (signupMode.ts).
          if (outcome.status === 'failed' && outcome.reason === 'signup-closed') observe('cognito', 'waitlist')
          setResult(outcome)
        },
        (error: unknown) => {
          console.error('Could not finish the redirect sign-in.', error)
          if (live) setResult({ status: 'failed', reason: 'failed' })
        },
      )
    return () => {
      live = false
    }
  }, [service, refresh, observe])

  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  if (result === null) return <Waiting />

  const toSignIn: AuthRouteState = headed === null ? {} : { from: headed }
  if (result.status === 'signed-in' && state.status === 'signed-in') return <Navigate to={headed ?? HOME} replace />
  if (result.status === 'none') {
    if (state.status === 'loading') return <Waiting />
    return state.status === 'signed-in' ? <Navigate to={headed ?? HOME} replace /> : <Navigate to="/sign-in" replace state={toSignIn} />
  }

  // Amplify said yes but the session read after it found none: say so rather than wait for ever.
  const copy = copyFor(result.status === 'failed' ? result.reason : 'failed', named(social?.providers ?? []))
  return (
    <AuthCard
      title={copy.title}
      description={copy.description}
      footer={
        mode === 'waitlist' ? (
          <>
            {waitlistEntry.signInPrompt}{' '}
            <Link to={WAITLIST_PATH} className="text-link">
              {waitlistEntry.signInLink}
            </Link>
          </>
        ) : (
          <>
            New to PhishAI?{' '}
            <Link to={SIGN_UP_PATH} className="text-link">
              Create an account
            </Link>
          </>
        )
      }
    >
      <title>{`${copy.title} · PhishAI`}</title>
      <div className="flex flex-col gap-4">
        {copy.message && <Message tone={copy.tone}>{copy.message}</Message>}
        {copy.next === 'provider' && <ProviderButtons returnTo={headed} />}
        {copy.next === 'waitlist' && (
          <Link to={WAITLIST_PATH} className="btn btn-primary w-full">
            {waitlistEntry.signInLink}
          </Link>
        )}
        <Link to="/sign-in" state={toSignIn} className={`btn w-full ${copy.next === 'password' ? 'btn-primary' : 'btn-secondary'}`}>
          Sign in with email
        </Link>
      </div>
    </AuthCard>
  )
}
