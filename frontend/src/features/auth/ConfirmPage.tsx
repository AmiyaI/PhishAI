import { useRef, useState, type SubmitEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { useAuth } from '../../auth/useAuth.ts'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { AuthCard } from './AuthCard.tsx'
import { AuthLoadFailed } from './AuthLoadFailed.tsx'
import { AuthUnavailable } from './AuthUnavailable.tsx'
import { readAuthRouteState } from './routeState.ts'
import { useAuthAction } from './useAuthAction.ts'
import { codeError, emailError } from './validation.ts'

export function ConfirmPage() {
  const { state, service } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [email, setEmail] = useState(readAuthRouteState(location.state).email ?? '')
  const [code, setCode] = useState('')
  const [errors, setErrors] = useState<{ email?: string | null; code?: string | null }>({})
  const [resent, setResent] = useState<string | null>(null)
  const action = useAuthAction()
  const emailRef = useRef<HTMLInputElement>(null)
  const codeRef = useRef<HTMLInputElement>(null)

  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  const auth = service

  async function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = { email: emailError(email), code: codeError(code) }
    setErrors(next)
    const firstInvalid = next.email ? emailRef.current : next.code ? codeRef.current : null
    if (firstInvalid) {
      firstInvalid.focus()
      return
    }
    await action.run(async () => {
      const address = email.trim()
      await auth.confirmSignUp(address, code.trim())
      await navigate('/sign-in', {
        state: { email: address, notice: 'Account confirmed. Sign in to start training.' },
      })
    })
  }

  async function onResend() {
    const problem = emailError(email)
    setErrors({ email: problem })
    setResent(null)
    if (problem) {
      emailRef.current?.focus()
      return
    }
    const address = email.trim()
    await action.run(async () => {
      await auth.resendSignUpCode(address)
      setResent(address)
    })
  }

  return (
    <AuthCard
      title="Check your email"
      description="We sent a 6 digit code to your inbox. Enter it to confirm your account."
      footer={
        <>
          Already confirmed?{' '}
          <Link to="/sign-in" state={{ email }} className="text-link">
            Sign in
          </Link>
        </>
      }
    >
      <form noValidate onSubmit={(event) => void onSubmit(event)} className="flex flex-col gap-4">
        {action.error && <Message tone="error">{action.error}</Message>}
        {resent && <Message tone="success">We sent a new code to {resent}.</Message>}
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
          ref={codeRef}
          label="Confirmation code"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          maxLength={6}
          value={code}
          error={errors.code ?? null}
          onChange={(event) => {
            setCode(event.target.value)
          }}
        />
        <div className="mt-2 flex flex-col gap-3 sm:flex-row">
          <button type="submit" className="btn btn-primary" disabled={action.pending} aria-busy={action.pending}>
            Confirm account
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={action.pending}
            onClick={() => void onResend()}
          >
            Send a new code
          </button>
        </div>
      </form>
    </AuthCard>
  )
}
