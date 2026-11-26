import { ArrowRightIcon } from '@phosphor-icons/react'
import { useMutation } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState, type SubmitEvent } from 'react'
import { Link, Navigate, useLocation } from 'react-router'
import { ApiError } from '../../api/client.ts'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import { useApi } from '../../api/useApi.ts'
import type { WaitlistRequest } from '../../api/types.ts'
import { SIGNUP_CLOSED_MESSAGE } from '../../auth/errors.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { SIGN_UP_PATH, useLiveSignup } from '../../site/signupMode.ts'
import { AuthCard } from '../auth/AuthCard.tsx'
import { readAuthRouteState } from '../auth/routeState.ts'
import { emailError } from '../auth/validation.ts'
import { CONSENT, CONSENT_VERSION } from './consent.ts'
import { waitlistErrors, waitlistPage } from './content.ts'
import { SignupSwitching } from './SignupSwitching.tsx'
import { arrivalSource } from './source.ts'

const ERRORS: ErrorCopy = {
  fallback: waitlistErrors.fallback,
  code: {
    validation_error: waitlistErrors.invalid,
    waitlist_full: waitlistErrors.full,
    signup_open: waitlistErrors.signupOpen,
  },
  // The waitlist counts requests per network address and for everyone; the reset time
  // from Retry-After is appended (errorMessage.ts).
  quota: { user: waitlistErrors.networkLimit, global: waitlistErrors.everyoneLimit },
}

/**
 * The waitlist form, shown in place of sign up while the environment's sign up mode is
 * waitlist. The API answers every accepted request alike (a new address, a listed one, one
 * past its retention, a caught bot), so the success state is a receipt: it never says
 * the address is on the list, only what happens if it is.
 */
export function WaitlistPage() {
  const live = useLiveSignup()
  const { state } = useAuth()
  const api = useApi()
  const location = useLocation()
  // Sign up refused because the pool has closed hands the typed address over.
  const [email, setEmail] = useState(() => readAuthRouteState(location.state).email ?? '')
  // The hidden field. People never see or reach it; a program filling every input does,
  // and the API then answers as usual and stores nothing.
  const [website, setWebsite] = useState('')
  const [fieldError, setFieldError] = useState<string | null>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const doneRef = useRef<HTMLHeadingElement>(null)
  const consentId = useId()
  const honeypotId = useId()
  const join = useMutation({
    mutationFn: (body: WaitlistRequest) => api.joinWaitlist(body),
    // The API's answer says which mode the environment is really in (src/site/signupMode.ts).
    onSuccess: () => {
      live.observe('api', 'waitlist')
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return
      if (error.code === 'signup_open') live.observe('api', 'open')
      if (error.code === 'waitlist_full') live.observe('api', 'waitlist')
    },
  })
  // The form is replaced by the confirmation, so focus moves there instead of being lost.
  useEffect(() => {
    if (join.isSuccess) doneRef.current?.focus()
  }, [join.isSuccess])

  const signupOpen = join.error instanceof ApiError && join.error.code === 'signup_open'
  if (live.switching) {
    return (
      <AuthCard title={waitlistPage.title} description={waitlistPage.description}>
        <SignupSwitching />
      </AuthCard>
    )
  }
  // In open mode there is no waitlist, except to say so when this very page was told.
  if (live.mode !== 'waitlist' && !signupOpen) return <Navigate to={SIGN_UP_PATH} replace />
  if (state.status === 'signed-in') return <Navigate to="/app/train" replace />

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (join.isPending) return
    const invalid = emailError(email)
    setFieldError(invalid)
    if (invalid) {
      emailRef.current?.focus()
      return
    }
    const source = arrivalSource()
    join.mutate({
      email: email.trim(),
      consentVersion: CONSENT_VERSION,
      ...(source ? { source } : {}),
      ...(website ? { website } : {}),
    })
  }

  return (
    <AuthCard
      title={waitlistPage.title}
      description={waitlistPage.description}
      footer={
        <>
          {waitlistPage.haveAccount}{' '}
          <Link to="/sign-in" className="text-link">
            {waitlistPage.signIn}
          </Link>
        </>
      }
    >
      {join.isSuccess ? (
        <div className="flex flex-col gap-4">
          <Message tone="success">
            <h2 ref={doneRef} tabIndex={-1} className="title-3 focus:outline-none">
              {waitlistPage.successTitle}
            </h2>
            <p className="body-5 text-ink-muted">{waitlistPage.successBody}</p>
          </Message>
          <Link to="/#demo" className="btn btn-primary self-start">
            {waitlistPage.tryDemo}
            <ArrowRightIcon aria-hidden size={18} weight="bold" />
          </Link>
        </div>
      ) : (
        <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4" aria-busy={join.isPending}>
          {live.closedByServer && !join.isError && <Message tone="error">{SIGNUP_CLOSED_MESSAGE}</Message>}
          {join.isError && (
            <ErrorMessage
              error={describeError(join.error, ERRORS)}
              action={
                signupOpen ? (
                  <Link to={SIGN_UP_PATH} className="text-link">
                    {waitlistErrors.createAccount}
                  </Link>
                ) : undefined
              }
            />
          )}
          <Field
            ref={emailRef}
            label={waitlistPage.emailLabel}
            name="email"
            type="email"
            autoComplete="email"
            inputMode="email"
            value={email}
            error={fieldError}
            onChange={(event) => {
              setEmail(event.target.value)
            }}
          />
          <div aria-hidden="true" inert className="sr-only">
            <label htmlFor={honeypotId}>Leave this field empty</label>
            <input
              id={honeypotId}
              name="leave-empty"
              type="text"
              tabIndex={-1}
              autoComplete="off"
              value={website}
              onChange={(event) => {
                setWebsite(event.target.value)
              }}
            />
          </div>
          <p id={consentId} className="caption-2 text-ink-muted">
            {CONSENT.map((part) =>
              typeof part === 'string' ? (
                part
              ) : (
                <a key={part.href} href={part.href} className="text-link">
                  {part.text}
                </a>
              ),
            )}{' '}
            {waitlistPage.privacyLead}{' '}
            <Link to="/privacy" className="text-link">
              {waitlistPage.privacyLink}
            </Link>{' '}
            {waitlistPage.privacyTail}
          </p>
          <button
            type="submit"
            className="btn btn-primary mt-2"
            disabled={join.isPending}
            aria-busy={join.isPending}
            aria-describedby={consentId}
          >
            {join.isPending ? waitlistPage.submitting : waitlistPage.submit}
          </button>
        </form>
      )}
    </AuthCard>
  )
}
