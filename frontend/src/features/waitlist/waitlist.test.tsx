import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { afterEach, describe, expect, it } from 'vitest'
import type { WaitlistRequest } from '../../api/types.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { gatewayError, problem, quotaExceeded, server } from '../../test/server.ts'
import { CONTACT_EMAIL } from '../../site/contact.ts'
import { CONSENT_TEXT, CONSENT_VERSION } from './consent.ts'
import { waitlistEntry, waitlistErrors, waitlistPage } from './content.ts'
import { rememberArrivalSource, sourceFromSearch } from './source.ts'

function captureJoins(): WaitlistRequest[] {
  const bodies: WaitlistRequest[] = []
  server.use(
    http.post(`${API_URL}/v1/waitlist`, async ({ request }) => {
      bodies.push((await request.json()) as WaitlistRequest)
      return HttpResponse.json({ status: 'received' }, { status: 202 })
    }),
  )
  return bodies
}

async function join(address = 'dana@example.com') {
  await userEvent.type(await screen.findByLabelText('Email'), address)
  await userEvent.click(screen.getByRole('button', { name: 'Join the waitlist' }))
}

afterEach(() => {
  rememberArrivalSource('')
})

describe('in waitlist mode', () => {
  it('sends the sign up route to the waitlist form', async () => {
    const { router } = renderApp('/sign-up', { auth: createFakeAuth(), signupMode: 'waitlist' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/waitlist')
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
  })

  it('works without Cognito: the waitlist needs no account', async () => {
    renderApp('/waitlist', { auth: null, signupMode: 'waitlist' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeInTheDocument()
  })

  it('joins with the address, the consent version and no token, then confirms', async () => {
    const bodies = captureJoins()
    renderApp('/waitlist', { auth: createFakeAuth(), signupMode: 'waitlist' })
    const consent = await screen.findByText((_, element) => element?.tagName === 'P' && element.textContent.includes(CONSENT_TEXT))
    expect(within(consent).getByRole('link', { name: CONTACT_EMAIL })).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
    await join('  Dana@Example.com ')
    const done = await screen.findByRole('heading', { name: 'Request received' })
    expect(done).toHaveFocus()
    expect(done.closest('[role="status"]')).toHaveTextContent('If this address is on the waitlist when accounts open, PhishAI will email it once to say so.')
    expect(bodies).toEqual([{ email: 'Dana@Example.com', consentVersion: CONSENT_VERSION }])
    expect(screen.queryByLabelText('Email')).not.toBeInTheDocument()
    expect(within(screen.getByRole('main')).getByRole('link', { name: 'Try the demo' })).toHaveAttribute('href', '/#demo')
  })

  it('sends the coarse source the visitor arrived with, and nothing else', async () => {
    rememberArrivalSource('?utm_source=newsletter-42&utm_medium=CPC&utm_campaign=spring')
    const bodies = captureJoins()
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    await screen.findByRole('heading', { name: 'Request received' })
    expect(bodies).toEqual([{ email: 'dana@example.com', consentVersion: CONSENT_VERSION, source: 'ads' }])
  })

  it('checks the address before sending anything', async () => {
    const bodies = captureJoins()
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await userEvent.click(await screen.findByRole('button', { name: 'Join the waitlist' }))
    expect(screen.getByText('Enter your email address.')).toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveFocus()
    expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
    await join('not-an-address')
    expect(screen.getByText('Enter an email address like name@example.com.')).toBeInTheDocument()
    expect(bodies).toEqual([])
  })

  it('hides the extra field from people, keyboards and screen readers', async () => {
    const { container } = renderApp('/waitlist', { signupMode: 'waitlist' })
    await screen.findByLabelText('Email')
    const hidden = container.querySelector('input[name="leave-empty"]')
    expect(hidden).not.toBeNull()
    expect(hidden).toHaveAttribute('tabindex', '-1')
    expect(hidden?.closest('[aria-hidden="true"]')).toHaveAttribute('inert')
    expect(screen.getAllByRole('textbox')).toHaveLength(1)
  })

  it('shows the busy state while the request runs and allows one submission', async () => {
    let release: () => void = () => undefined
    let calls = 0
    server.use(
      http.post(`${API_URL}/v1/waitlist`, async () => {
        calls += 1
        await new Promise<void>((resolve) => {
          release = resolve
        })
        return HttpResponse.json({ status: 'received' }, { status: 202 })
      }),
    )
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    const busy = await screen.findByRole('button', { name: 'Joining' })
    expect(busy).toBeDisabled()
    expect(busy).toHaveAttribute('aria-busy', 'true')
    await userEvent.click(busy)
    release()
    await screen.findByRole('heading', { name: 'Request received' })
    expect(calls).toBe(1)
  })

  // A refusal speaks of this request only: an earlier request may have listed the address.
  it.each([
    ['the network limit', () => quotaExceeded(undefined, { kind: 'waitlist', scope: 'user' }), 'Too many sign ups came from your network today, so PhishAI could not take this request.'],
    ['the limit for everyone', () => quotaExceeded(undefined, { kind: 'waitlist', scope: 'global' }), 'The waitlist has taken all it can for today, so PhishAI could not take this request.'],
    ['a full list', () => problem(409, 'waitlist_full'), 'The waitlist is full right now, so PhishAI could not take this request.'],
    ['a refused address', () => problem(400, 'validation_error'), 'PhishAI could not accept that address. Check it and try again.'],
  ])('explains %s and keeps the address to try again', async (_, respond, message) => {
    server.use(http.post(`${API_URL}/v1/waitlist`, respond))
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(message)
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
    expect(screen.getByRole('button', { name: 'Join the waitlist' })).toBeEnabled()
  })

  it('says when the reset is for a limit', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => quotaExceeded(undefined, { kind: 'waitlist', scope: 'user' })))
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    expect(await screen.findByRole('alert')).toHaveTextContent(/It resets in 3 hours and 12 minutes/)
  })

  it('offers sign up if the API says accounts are open after all', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => problem(409, 'signup_open')))
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Accounts are open now, so there is no waitlist.')
    expect(within(alert).getByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/sign-up')
  })

  // Review round four (Codex): the join was stored, then the count read failed and the
  // answer was a 500, and the page said "Your address was not saved". Any failure that is
  // not one of the contract's refusals may come after the join was stored, so it says the
  // outcome is unknown and that sending again is safe, and never that nothing was saved.
  it.each([
    ['the network drops', () => HttpResponse.error()],
    ['the function fails', () => problem(500, 'internal_error')],
    ['storage stays busy', () => problem(503, 'service_unavailable', {}, { 'Retry-After': '2' })],
    ['the gateway answers 502', () => gatewayError(502, 'Bad Gateway')],
    ['the gateway answers 503', () => gatewayError(503, 'Service Unavailable')],
    ['the gateway answers 504', () => gatewayError(504, 'Gateway Timeout')],
    ['the gateway throttles', () => gatewayError(429, 'Too Many Requests')],
    ['the receipt cannot be read', () => HttpResponse.json({ status: 'kept' }, { status: 202 })],
  ])('says the outcome is unknown and a retry is safe when %s', async (_, respond) => {
    server.use(http.post(`${API_URL}/v1/waitlist`, respond))
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(waitlistErrors.unknown)
    expect(alert).not.toHaveTextContent(/not saved|nothing was|not stored/i)
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
    expect(screen.getByRole('button', { name: 'Join the waitlist' })).toBeEnabled()
  })

  it('lets the visitor send again after an unknown outcome, and confirms it', async () => {
    let calls = 0
    server.use(
      http.post(`${API_URL}/v1/waitlist`, () => {
        calls += 1
        return calls === 1 ? problem(500, 'internal_error') : HttpResponse.json({ status: 'received' }, { status: 202 })
      }),
    )
    renderApp('/waitlist', { signupMode: 'waitlist' })
    await join()
    await screen.findByRole('alert')
    await userEvent.click(screen.getByRole('button', { name: 'Join the waitlist' }))
    await screen.findByRole('heading', { name: 'Request received' })
    expect(calls).toBe(2)
  })

  it('leads the sign in page to the waitlist, and sign in itself still works', async () => {
    const auth = createFakeAuth()
    const { router } = renderApp('/sign-in', { auth, signupMode: 'waitlist' })
    const link = await screen.findByRole('link', { name: 'Join the waitlist' })
    expect(link).toHaveAttribute('href', '/waitlist')
    expect(screen.queryByRole('link', { name: 'Create an account' })).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Email'), 'dana@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
    expect(auth.signIn).toHaveBeenCalledWith('dana@example.com', 'Correct horse 1!')
  })

  it('sends a signed in learner on to the app', async () => {
    const auth = createFakeAuth({ signedIn: true })
    const { router } = renderApp('/waitlist', { auth, signupMode: 'waitlist' })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
  })
})

describe('in open mode', () => {
  it('sends the waitlist route to sign up', async () => {
    const { router } = renderApp('/waitlist', { auth: createFakeAuth(), signupMode: 'open' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Create your account' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-up')
  })

  it('keeps the sign in page link to sign up', async () => {
    renderApp('/sign-in', { auth: createFakeAuth(), signupMode: 'open' })
    expect(await screen.findByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/sign-up')
    expect(screen.queryByRole('link', { name: 'Join the waitlist' })).not.toBeInTheDocument()
  })
})

describe('sourceFromSearch', () => {
  it.each([
    ['', undefined],
    ['?utm_source=google', undefined],
    ['?utm_medium=cpc', 'ads'],
    ['?utm_medium=Paid-Social', 'ads'],
    ['?utm_medium=social', 'social'],
    ['?utm_medium=newsletter', 'email'],
    ['?utm_medium=organic', 'search'],
    ['?utm_medium=referral', 'referral'],
    ['?utm_medium=(none)', 'direct'],
    ['?utm_medium=billboard', 'other'],
    ['?utm_medium=%20', undefined],
    ['?utm_medium=constructor', 'other'],
  ] as const)('reads %s as %s', (search, source) => {
    expect(sourceFromSearch(search)).toBe(source)
  })
})

// Codex, review round three: a repeat of an entry past its retention (not yet deleted by
// TTL) is answered 202 like any other, but the export leaves it out, so "You are on the
// waitlist" and "PhishAI will email this address" were untrue for it. The API cannot say
// which accepted request was which (no answer depends on what is listed), so no copy of
// any state may promise a particular address a place on the list or an email.
describe('the waitlist copy', () => {
  const texts = [
    waitlistPage.description,
    waitlistPage.successTitle,
    waitlistPage.successBody,
    ...Object.values(waitlistErrors),
    ...Object.values(waitlistEntry).filter((v): v is string => typeof v === 'string'),
    ...Object.values(waitlistEntry.faqAnswers),
  ]

  it.each(texts)('promises no particular address a place or an email: %s', (text) => {
    expect(text).not.toMatch(/you are on the (wait)?list|will (email|tell|notify|contact) (you|this address|your address)/i)
  })

  // No state may say what is stored for the address: a refusal leaves an earlier join in
  // place, and any other failure may come after this one was stored (review round four).
  it.each(texts)('asserts nothing about what is stored for the address: %s', (text) => {
    expect(text).not.toMatch(/not (been )?(saved|stored|kept|recorded|added)|nothing (was|is) (saved|stored|kept)|your address (is|was) (not|never)/i)
  })

  it('confirms every accepted request with the same receipt, conditional on the address being listed', () => {
    expect(waitlistPage.successTitle).toBe('Request received')
    expect(waitlistPage.successBody).toMatch(/^If this address is on the waitlist when accounts open, /)
  })
})
