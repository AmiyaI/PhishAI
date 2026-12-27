import { useMutation } from '@tanstack/react-query'
import { useEffect, useId, useRef, useState, type SubmitEvent } from 'react'
import { Link } from 'react-router'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { WaitlistInterest, WaitlistRequest } from '../../api/types.ts'
import { useApi } from '../../api/useApi.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { Field } from '../../components/Field.tsx'
import { Message } from '../../components/Message.tsx'
import { useBrowserReady } from '../../site/clientState.ts'
import { CONTACT_LINK } from '../../site/contact.ts'
import { emailError } from '../auth/validation.ts'
import { INTEREST_CONSENT_VERSION, interestConsent } from '../waitlist/interestConsent.ts'
import { arrivalSource } from '../waitlist/source.ts'
import { interestErrors, interestForm } from './content.ts'

/** The refusals the contract makes before anything is stored; anything else is an unknown outcome (waitlist/errors.ts). */
const ERRORS: ErrorCopy = {
  fallback: interestErrors.unknown,
  code: {
    validation_error: interestErrors.invalid,
    waitlist_full: interestErrors.full,
    // Only an API from before the interest lists answers this here (contract 1.12.0).
    signup_open: interestErrors.notYet,
  },
  quota: { user: interestErrors.networkLimit, global: interestErrors.everyoneLimit },
  unknownOutcome: {
    message: interestErrors.unknown,
    refusals: [
      { status: 400, codes: ['validation_error'] },
      { status: 409, codes: ['waitlist_full', 'signup_open'] },
      { status: 429, codes: ['quota_exceeded'] },
    ],
  },
}

function MailInstead() {
  return (
    <p className="body-6 text-ink-muted">
      {interestForm.instead}{' '}
      <a href={CONTACT_LINK.href} className="text-link">
        {CONTACT_LINK.text}
      </a>
      .
    </p>
  )
}

/**
 * One address for one offer's list (joinWaitlist with `interest`), whatever the sign up mode. The
 * API answers every accepted request alike, so the end is a receipt, never "you are on the list".
 */
export function InterestForm({ interest, submit }: { interest: WaitlistInterest; submit: string }) {
  const api = useApi()
  const built = !useBrowserReady()
  const [email, setEmail] = useState('')
  // The hidden field, as on the waitlist: a program fills it, and the API then stores nothing.
  const [website, setWebsite] = useState('')
  const [fieldError, setFieldError] = useState<string | null>(null)
  const emailRef = useRef<HTMLInputElement>(null)
  const doneRef = useRef<HTMLHeadingElement>(null)
  const consentId = useId()
  const honeypotId = useId()
  const ask = useMutation({ mutationFn: (body: WaitlistRequest) => api.joinWaitlist(body) })
  // The form is replaced by the receipt, so focus moves there instead of being lost.
  useEffect(() => {
    if (ask.isSuccess) doneRef.current?.focus()
  }, [ask.isSuccess])

  function onSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault()
    if (ask.isPending) return
    const invalid = emailError(email)
    setFieldError(invalid)
    if (invalid) {
      emailRef.current?.focus()
      return
    }
    const source = arrivalSource()
    ask.mutate({
      email: email.trim(),
      interest,
      consentVersion: INTEREST_CONSENT_VERSION,
      ...(source ? { source } : {}),
      ...(website ? { website } : {}),
    })
  }

  if (ask.isSuccess) {
    return (
      <Message tone="success">
        <h3 ref={doneRef} tabIndex={-1} className="title-3 focus:outline-none">
          {interestForm.successTitle}
        </h3>
        <p className="body-5 text-ink-muted">{interestForm.successBody}</p>
      </Message>
    )
  }
  return (
    <div className="auth-card flex flex-col gap-4">
      {built && (
        <>
          <p className="auth-pending body-3 text-ink-muted">Loading the form…</p>
          <p className="auth-noscript body-3 text-ink-muted">This form needs JavaScript. Without it, write an email.</p>
        </>
      )}
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4" aria-busy={ask.isPending}>
        {ask.isError && <ErrorMessage error={describeError(ask.error, ERRORS)} />}
        <Field
          ref={emailRef}
          label={interestForm.emailLabel}
          name="email"
          type="email"
          autoComplete="email"
          inputMode="email"
          spellCheck={false}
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
        <button type="submit" className="btn btn-primary btn-lg self-start" disabled={ask.isPending} aria-busy={ask.isPending} aria-describedby={consentId}>
          {ask.isPending ? interestForm.submitting : submit}
        </button>
        <p id={consentId} className="caption-2 text-ink-muted">
          {interestConsent(interest).map((part) =>
            typeof part === 'string' ? (
              part
            ) : (
              <a key={part.href} href={part.href} className="text-link">
                {part.text}
              </a>
            ),
          )}{' '}
          {interestForm.privacyLead}{' '}
          <Link to="/privacy" className="text-link">
            {interestForm.privacyLink}
          </Link>{' '}
          {interestForm.privacyTail}
        </p>
      </form>
      <MailInstead />
    </div>
  )
}
