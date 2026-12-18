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
import { PASSWORD_HINT, codeError, emailError, newPasswordError } from './validation.ts'

type Errors = { email?: string | null; code?: string | null; password?: string | null }

export function ForgotPasswordPage() {
  const { state, service } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [step, setStep] = useState<'request' | 'confirm'>('request')
  const [email, setEmail] = useState(readAuthRouteState(location.state).email ?? '')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [errors, setErrors] = useState<Errors>({})
  const action = useAuthAction()
  const emailRef = useRef<HTMLInputElement>(null)
  const codeRef = useRef<HTMLInputElement>(null)
  const passwordRef = useRef<HTMLInputElement>(null)

  if (!service || state.status === 'unavailable') return <AuthUnavailable />
  if (state.status === 'load-failed') return <AuthLoadFailed />
  const auth = service

  async function onRequest(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const problem = emailError(email)
    setErrors({ email: problem })
    if (problem) {
      emailRef.current?.focus()
      return
    }
    await action.run(async () => {
      await auth.resetPassword(email.trim())
      setStep('confirm')
    })
  }

  async function onConfirm(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    const next = { code: codeError(code), password: newPasswordError(password) }
    setErrors(next)
    const firstInvalid = next.code ? codeRef.current : next.password ? passwordRef.current : null
    if (firstInvalid) {
      firstInvalid.focus()
      return
    }
    await action.run(async () => {
      const address = email.trim()
      await auth.confirmResetPassword(address, code.trim(), password)
      await navigate('/sign-in', {
        state: { email: address, notice: 'Password changed. Sign in with your new password.' },
      })
    })
  }

  const footer = (
    <>
      Remembered it?{' '}
      <Link to="/sign-in" state={{ email }} className="text-link">
        Sign in
      </Link>
    </>
  )

  if (step === 'request') {
    return (
      <AuthCard title="Reset your password" description="Enter your email and we will send you a code to set a new password." footer={footer}>
        <form noValidate onSubmit={(event) => void onRequest(event)} className="flex flex-col gap-4">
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
          <button type="submit" className="btn btn-primary mt-2" disabled={action.pending} aria-busy={action.pending}>
            Send reset code
          </button>
        </form>
      </AuthCard>
    )
  }

  return (
    <AuthCard title="Set a new password" description="Enter the code from the email and choose a new password." footer={footer}>
      <form noValidate onSubmit={(event) => void onConfirm(event)} className="flex flex-col gap-4">
        <Message tone="success">We sent a code to {email.trim()} if an account exists for it.</Message>
        {action.error && <Message tone="error">{action.error}</Message>}
        <Field
          ref={codeRef}
          label="Reset code"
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
        <Field
          ref={passwordRef}
          label="New password"
          name="new-password"
          type="password"
          autoComplete="new-password"
          hint={PASSWORD_HINT}
          value={password}
          error={errors.password ?? null}
          onChange={(event) => {
            setPassword(event.target.value)
          }}
        />
        <button type="submit" className="btn btn-primary mt-2" disabled={action.pending} aria-busy={action.pending}>
          Set new password
        </button>
      </form>
    </AuthCard>
  )
}
