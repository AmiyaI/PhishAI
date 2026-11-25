import { useEffect, useState } from 'react'
import { Link, Navigate } from 'react-router'
import type { RedirectFailure, RedirectResult } from '../../auth/redirect.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { Message } from '../../components/Message.tsx'
import { PageLoading } from '../../routing/PageLoading.tsx'
import { AuthCard } from './AuthCard.tsx'
import { AuthLoadFailed } from './AuthLoadFailed.tsx'
import { AuthUnavailable } from './AuthUnavailable.tsx'
import { SocialSignIn } from './SocialSignIn.tsx'

const HOME = '/app/train'

type Copy = { title: string; description: string; message: string | null; tone: 'error' | 'success'; retry: boolean }

/** What the person is told for each way a redirect sign-in can end without signing in. */
const REDIRECT_COPY: Record<RedirectFailure, Copy> = {
  cancelled: {
    title: 'Sign in was cancelled',
    description: 'Nothing was changed. Choose how you want to sign in.',
    message: null,
    tone: 'error',
    retry: true,
  },
  'password-account': {
    title: 'Sign in with your password',
    description: 'Your progress is on the account you already have.',
    message:
      'This email already has a PhishAI account that signs in with a password, and we could not confirm it is the same person. Sign in with your email and password instead.',
    tone: 'error',
    retry: false,
  },
  linked: {
    title: 'One more step',
    description: 'Your progress stays on your existing account.',
    message: 'This sign-in is now connected to your PhishAI account. Continue once more to finish signing in.',
    tone: 'success',
    retry: true,
  },
  failed: {
    title: 'Sign in did not finish',
    description: 'Nothing was changed.',
    message: 'Signing in that way did not work. Try again, or sign in with your email and password.',
    tone: 'error',
    retry: true,
  },
}

/**
 * Where Cognito sends the browser back after Google or Apple (CALLBACK_PATH). Amplify
 * exchanges the code (with PKCE and the state it stored when the redirect began) as it
 * loads; this page waits for that, then goes where the person was headed, or says plainly
 * why it could not sign them in. It shows a loading state, never the signed out pages, while
 * it waits.
 */
export function AuthCallbackPage() {
  const { state, service, refresh } = useAuth()
  const [result, setResult] = useState<RedirectResult | null>(null)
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
          if (live) setResult(outcome)
        },
        (error: unknown) => {
          console.error('Could not finish the redirect sign-in.', error)
          if (live) setResult({ status: 'failed', reason: 'failed' })
        },
      )
    return () => {
      live = false
    }
  }, [service, refresh])

  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  if (result === null) return <PageLoading label="Signing you in" />

  if (result.status === 'signed-in' && state.status === 'signed-in') return <Navigate to={result.returnTo ?? HOME} replace />
  if (result.status === 'none') {
    if (state.status === 'loading') return <PageLoading label="Signing you in" />
    return <Navigate to={state.status === 'signed-in' ? HOME : '/sign-in'} replace />
  }

  // Amplify said yes but the session read after it found none: say so rather than wait for ever.
  const copy = REDIRECT_COPY[result.status === 'failed' ? result.reason : 'failed']
  return (
    <AuthCard
      title={copy.title}
      description={copy.description}
      footer={
        <>
          New to PhishAI?{' '}
          <Link to="/sign-up" className="text-link">
            Create an account
          </Link>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        {copy.message && <Message tone={copy.tone}>{copy.message}</Message>}
        {copy.retry && <SocialSignIn returnTo={null} />}
        <Link to="/sign-in" className={copy.retry ? 'btn btn-secondary w-full' : 'btn btn-primary w-full'}>
          Sign in with email
        </Link>
      </div>
    </AuthCard>
  )
}
