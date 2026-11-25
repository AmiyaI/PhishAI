import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { HttpResponse, http } from 'msw/http'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthError, SIGNUP_CLOSED_MESSAGE } from '../../auth/errors.ts'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { API_URL } from '../../test/fixtures.ts'
import { renderApp } from '../../test/render.tsx'
import { problem, server } from '../../test/server.ts'

// A page can outlive the build that served it: while signup_mode is being switched the
// user pool, the function and the published site change minutes apart, and a tab opened
// before keeps the old build. The site follows what the servers answer
// (src/site/signupMode.ts) instead of what it was built with.

const SWITCHING = 'Accounts are being switched over right now. Try again in a few minutes.'

function closedPool() {
  const auth = createFakeAuth()
  auth.signUp.mockRejectedValue(new AuthError('signup-closed', SIGNUP_CLOSED_MESSAGE))
  return auth
}

async function signUp(address = 'dana@example.com') {
  await userEvent.type(await screen.findByLabelText('Email'), address)
  await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
  await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
}

async function joinWaitlist() {
  const field = await screen.findByLabelText('Email')
  if (!(field as HTMLInputElement).value) await userEvent.type(field, 'dana@example.com')
  await userEvent.click(screen.getByRole('button', { name: 'Join the waitlist' }))
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('an open build after the user pool has closed sign up', () => {
  it('leads to the waitlist, says sign up is closed and keeps the address typed', async () => {
    const { router } = renderApp('/sign-up', { auth: closedPool(), signupMode: 'open' })
    await signUp('dana@example.com')
    expect(await screen.findByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/waitlist')
    expect(screen.getByRole('alert')).toHaveTextContent(SIGNUP_CLOSED_MESSAGE)
    expect(screen.queryByText('Email or password is incorrect.')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toHaveValue('dana@example.com')
  })

  it('then leads every entry point to the waitlist', async () => {
    const { router } = renderApp('/sign-up', { auth: closedPool(), signupMode: 'open' })
    await signUp()
    await screen.findByRole('heading', { level: 1, name: 'Join the waitlist' })
    await router.navigate('/sign-in')
    expect(await screen.findByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
    expect(screen.queryByRole('link', { name: 'Create an account' })).not.toBeInTheDocument()
    await router.navigate('/sign-up')
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/waitlist')
    })
  })
})

describe('a waitlist build after the API has opened sign up', () => {
  it('reaches the sign up form from "Create an account" instead of looping back', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => problem(409, 'signup_open')))
    const auth = createFakeAuth()
    const { router } = renderApp('/waitlist', { auth, signupMode: 'waitlist' })
    await joinWaitlist()
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Accounts are open now, so there is no waitlist.')
    await userEvent.click(within(alert).getByRole('link', { name: 'Create an account' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Create your account' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-up')
    await signUp()
    expect(auth.signUp).toHaveBeenCalledWith('dana@example.com', 'Correct horse 1!')
    await router.navigate('/sign-in')
    expect(await screen.findByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/sign-up')
  })
})

describe('while the user pool and the API disagree', () => {
  it('says accounts are being switched over on the waitlist, instead of sending the visitor back', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => problem(409, 'signup_open')))
    const { router } = renderApp('/sign-up', { auth: closedPool(), signupMode: 'open' })
    await signUp()
    await screen.findByRole('heading', { level: 1, name: 'Join the waitlist' })
    await joinWaitlist()
    expect(await screen.findByText(SWITCHING)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/waitlist')
    expect(screen.queryByRole('link', { name: 'Create an account' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Join the waitlist' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reload the page' })).toBeInTheDocument()
  })

  it('says the same on sign up when the pool refuses after the API said open', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => problem(409, 'signup_open')))
    const { router } = renderApp('/waitlist', { auth: closedPool(), signupMode: 'waitlist' })
    await joinWaitlist()
    await userEvent.click(within(await screen.findByRole('alert')).getByRole('link', { name: 'Create an account' }))
    await signUp()
    expect(await screen.findByText(SWITCHING)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/sign-up')
    expect(screen.queryByRole('button', { name: 'Create account' })).not.toBeInTheDocument()
  })

  it('reloads the page only when the visitor asks: a full reload loads the newly published build', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => problem(409, 'signup_open')))
    const reload = vi.fn()
    const { origin, href } = window.location
    vi.stubGlobal('location', { origin, href, reload })
    renderApp('/sign-up', { auth: closedPool(), signupMode: 'open' })
    await signUp()
    await joinWaitlist()
    expect(reload).not.toHaveBeenCalled()
    await userEvent.click(await screen.findByRole('button', { name: 'Reload the page' }))
    expect(reload).toHaveBeenCalledOnce()
  })
})

describe('answers that agree with the build', () => {
  it('change nothing: a join that succeeds in waitlist mode confirms as before', async () => {
    server.use(http.post(`${API_URL}/v1/waitlist`, () => HttpResponse.json({ status: 'received' }, { status: 202 })))
    renderApp('/waitlist', { auth: createFakeAuth(), signupMode: 'waitlist' })
    await joinWaitlist()
    expect(await screen.findByRole('heading', { name: 'You are on the waitlist' })).toBeInTheDocument()
    expect(screen.queryByText(SWITCHING)).not.toBeInTheDocument()
  })
})
