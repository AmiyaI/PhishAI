import { useRef, useState, type SubmitEvent } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router'
import { useAuth } from '../../auth/useAuth.ts'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { SIGN_UP_PATH, WAITLIST_PATH, useSignupMode } from '../../site/signupMode.ts'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { waitlistEntry } from '../waitlist/content.ts'
import { AuthCard } from './AuthCard.tsx'
import { AuthLoadFailed } from './AuthLoadFailed.tsx'
import { AuthUnavailable } from './AuthUnavailable.tsx'
import { SocialSignIn } from './SocialSignIn.tsx'
import { readAuthRouteState } from './routeState.ts'
import { useAuthAction } from './useAuthAction.ts'
import { emailError, requiredError } from './validation.ts'

export function SignInPage() {
  const { state, service, refresh } = useAuth()
  const mode = useSignupMode()
  const team = useTeamFeature()
  const location = useLocation()
  const navigate = useNavigate()
  const routeState = readAuthRouteState(location.state)
  const [email, setEmail] = useState(routeState.email ?? '')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<{ email?: string | null; password?: string | null }>({})
  const action = useAuthAction()
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  if (state.status === 'signed-in') return <Navigate to={routeState.from ?? '/app'} replace />
  const auth = service

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = { email: emailError(email), password: requiredError(password, 'password') }
    setErrors(next)
    const firstInvalid = next.email ? emailRef.current : next.password ? passwordRef.current : null
    if (firstInvalid) {
      firstInvalid.focus()
      return
    }

    await action.run(async () => {
      const outcome = await auth.signIn(email.trim(), password)
      if (outcome === 'confirm-sign-up') {
        await navigate('/confirm', { state: { email: email.trim() } })
        return
      }
      await refresh()
    })
  }

  return (
    <AuthCard
      title="Sign in"
      description={team?.signInDescription(routeState.from) ?? 'Pick up your training where you left off.'}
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
      <div className="flex flex-col gap-4">
        <SocialSignIn returnTo={routeState.from ?? null} />
        <form noValidate onSubmit={(event) => void onSubmit(event)} className="flex flex-col gap-4">
          {routeState.expired && <Message tone="error">Your session ended. Sign in again to continue.</Message>}
          {routeState.notice && <Message tone="success">{routeState.notice}</Message>}
          {action.error && <Message tone="error">{action.error}</Message>}
          <Field
            ref={emailRef}
            label="Email"
            name="email"
            type="email"
            autoComplete="email"
            value={email}
            error={errors.email ?? null}
            onChange={(event) => {
              setEmail(event.target.value)
            }}
          />
          <Field
            ref={passwordRef}
            label="Password"
            name="password"
            type="password"
            autoComplete="current-password"
            value={password}
            error={errors.password ?? null}
            onChange={(event) => {
              setPassword(event.target.value)
            }}
          />
          <Link to="/forgot-password" state={{ email }} className="text-link self-start body-6">
            Forgot your password?
          </Link>
          <button type="submit" className="btn btn-primary mt-2" disabled={action.pending} aria-busy={action.pending}>
            {action.pending ? 'Signing in' : 'Sign in'}
          </button>
        </form>
      </div>
    </AuthCard>
  )
}
