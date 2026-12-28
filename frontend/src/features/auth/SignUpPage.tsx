import { useRef, useState, type SubmitEvent } from 'react'
import { Link, Navigate, useNavigate } from 'react-router'
import { useAuth } from '../../auth/useAuth.ts'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { toAuthError } from '../../auth/errors.ts'
import { WAITLIST_PATH, useLiveSignup } from '../../site/signupMode.ts'
import { useSocialFeature } from '../../site/socialFeature.ts'
import { SignupSwitching } from '../waitlist/SignupSwitching.tsx'
import { AuthCard } from './AuthCard.tsx'
import { AuthLoadFailed } from './AuthLoadFailed.tsx'
import { AuthUnavailable } from './AuthUnavailable.tsx'
import { useAuthAction } from './useAuthAction.ts'
import { PASSWORD_HINT, emailError, newPasswordError } from './validation.ts'

const DESCRIPTION = 'Get scenarios aimed at the warning signs you miss, the message analyzer and a record of your progress.'

export function SignUpPage() {
  const { state, service } = useAuth()
  const live = useLiveSignup()
  const social = useSocialFeature()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<{ email?: string | null; password?: string | null }>({})
  const action = useAuthAction()
  const emailRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  if (live.switching) {
    return (
      <AuthCard title="Create your account" description={DESCRIPTION}>
        <SignupSwitching />
      </AuthCard>
    )
  }
  // The user pool refuses sign up in waitlist mode (infra/cognito.tf), so the form is not
  // shown: the waitlist is, with the address already typed here.
  if (live.mode === 'waitlist') {
    const address = email.trim()
    return <Navigate to={WAITLIST_PATH} replace state={address ? { email: address } : undefined} />
  }
  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  if (state.status === 'signed-in') return <Navigate to="/app" replace />
  const auth = service

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = { email: emailError(email), password: newPasswordError(password) }
    setErrors(next)
    const firstInvalid = next.email ? emailRef.current : next.password ? passwordRef.current : null
    if (firstInvalid) {
      firstInvalid.focus()
      return
    }

    await action.run(async () => {
      const address = email.trim()
      let outcome
      try {
        outcome = await auth.signUp(address, password)
      } catch (caught) {
        // The pool takes no new accounts: this build is older than the environment's mode
        // (src/site/signupMode.ts). Follow it to the waitlist instead of showing an error.
        if (toAuthError(caught).code === 'signup-closed') {
          live.observe('cognito', 'waitlist')
          return
        }
        throw caught
      }
      live.observe('cognito', 'open')
      if (outcome === 'confirm-sign-up') {
        await navigate('/confirm', { state: { email: address } })
      } else {
        await navigate('/sign-in', { state: { email: address, notice: 'Account created. Sign in to start training.' } })
      }
    })
  }

  return (
    <AuthCard
      title="Create your account"
      description={DESCRIPTION}
      footer={
        <>
          Already have an account?{' '}
          <Link to="/sign-in" className="text-link">
            Sign in
          </Link>
        </>
      }
    >
      {/* No page to go back to: the callback finds an invitation this tab still has on its own. */}
      {social && <social.Buttons returnTo={null} />}
      <form noValidate onSubmit={(event) => void onSubmit(event)} className="flex flex-col gap-4">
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
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          value={password}
          error={errors.password ?? null}
          onChange={(event) => {
            setPassword(event.target.value)
          }}
        />
        <p className="caption-2 text-ink-muted">
          By creating an account you agree to the{' '}
          <Link to="/terms" className="text-link">
            terms
          </Link>{' '}
          and the{' '}
          <Link to="/privacy" className="text-link">
            privacy policy
          </Link>
          .
        </p>
        <button type="submit" className="btn btn-primary mt-2" disabled={action.pending} aria-busy={action.pending}>
          {action.pending ? 'Creating account' : 'Create account'}
        </button>
      </form>
    </AuthCard>
  )
}
