import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { AuthError } from '../../auth/errors.ts'
import type { RedirectResult } from '../../auth/redirect.ts'
import { TEST_USER, createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'

describe('Continue with Google and Apple', () => {
  it.each(['/sign-in', '/sign-up'])('%s shows no provider button when the environment offers none', async (path) => {
    renderApp(path, { auth: createFakeAuth() })
    expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Continue with/ })).not.toBeInTheDocument()
    expect(screen.queryByText('or use your email')).not.toBeInTheDocument()
  })

  it.each(['/sign-in', '/sign-up'])('%s shows each offered provider, Google first, above the email form', async (path) => {
    renderApp(path, { auth: createFakeAuth({ socialProviders: ['google', 'apple'] }) })
    const buttons = await screen.findAllByRole('button', { name: /^Continue with/ })
    expect(buttons.map((button) => button.textContent)).toEqual(['Continue with Google', 'Continue with Apple'])
    // The logos are decoration: the button's name is its text.
    for (const button of buttons) expect(within(button).queryByRole('img')).not.toBeInTheDocument()
    expect(screen.getByLabelText('Email')).toBeInTheDocument()
  })

  it('shows only the providers the environment offers', async () => {
    renderApp('/sign-in', { auth: createFakeAuth({ socialProviders: ['apple'] }) })
    expect(await screen.findByRole('button', { name: 'Continue with Apple' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Continue with Google' })).not.toBeInTheDocument()
  })

  it('starts the provider sign-in with the page the person was going to', async () => {
    const auth = createFakeAuth({ socialProviders: ['google', 'apple'] })
    renderApp('/sign-in', { auth, state: { from: '/app/progress' } })
    await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(auth.signInWithProvider).toHaveBeenCalledWith('google', '/app/progress')
    // Busy until the browser leaves; neither button can start a second redirect.
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toHaveAttribute('aria-busy', 'true')
    expect(screen.getByRole('button', { name: 'Continue with Apple' })).toBeDisabled()
  })

  it('says so when the redirect cannot start, and lets the person try again', async () => {
    const auth = createFakeAuth({ socialProviders: ['google'] })
    auth.signInWithProvider.mockRejectedValueOnce(new AuthError('network', 'Check your connection and try again.'))
    renderApp('/sign-up', { auth })
    await userEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Check your connection and try again.')
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeEnabled()
  })

  it('leaves the email and password sign in as it was', async () => {
    const auth = createFakeAuth({ socialProviders: ['google', 'apple'] })
    const { router } = renderApp('/sign-in', { auth })
    await userEvent.type(await screen.findByLabelText('Email'), TEST_USER.email ?? '')
    await userEvent.type(screen.getByLabelText('Password'), 'Correct horse 1!')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/train')
    })
    expect(auth.signInWithProvider).not.toHaveBeenCalled()
  })
})

function callbackWith(result: RedirectResult, options: { signedIn?: boolean } = {}) {
  const auth = createFakeAuth({ socialProviders: ['google', 'apple'] })
  auth.completeSignInRedirect.mockImplementation(() => {
    // Amplify stores the session as it finishes; the page reads it next.
    if (result.status === 'signed-in' && options.signedIn !== false) auth.switchUser(TEST_USER)
    return Promise.resolve(result)
  })
  return { auth, ...renderApp('/auth/callback', { auth }) }
}

describe('the sign-in callback', () => {
  it('waits without showing the signed out pages, then opens the page the person was going to', async () => {
    const { router } = callbackWith({ status: 'signed-in', returnTo: '/app/progress' })
    expect(screen.getByRole('status', { name: 'Signing you in' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Sign in' })).not.toBeInTheDocument()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/progress')
    })
  })

  it('opens practice when there was nowhere else to go', async () => {
    const { router } = callbackWith({ status: 'signed-in', returnTo: null })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app/train')
    })
  })

  it('says plainly that a cancelled sign-in changed nothing, and offers every way back in', async () => {
    callbackWith({ status: 'failed', reason: 'cancelled' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in was cancelled' })).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Google' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign in with email' })).toHaveAttribute('href', '/sign-in')
  })

  it('sends an email that already has a password account to the password sign in, without a provider retry', async () => {
    callbackWith({ status: 'failed', reason: 'password-account' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in with your password' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('already has a PhishAI account that signs in with a password')
    expect(screen.queryByRole('button', { name: /Continue with/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Sign in with email' })).toHaveAttribute('href', '/sign-in')
  })

  it('after linking, asks for one more continue and says the progress is kept', async () => {
    callbackWith({ status: 'failed', reason: 'linked' })
    expect(await screen.findByRole('heading', { level: 1, name: 'One more step' })).toBeInTheDocument()
    expect(screen.getByText(/now connected to your PhishAI account/).closest('[role="status"]')).not.toBeNull()
    expect(screen.getByText('Your progress stays on your existing account.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Continue with Apple' })).toBeInTheDocument()
  })

  it('reports a provider error without guessing at it', async () => {
    callbackWith({ status: 'failed', reason: 'failed' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('Signing in that way did not work')
  })

  it('reports a sign-in Amplify accepted but whose session cannot be read, instead of waiting for ever', async () => {
    callbackWith({ status: 'signed-in', returnTo: null }, { signedIn: false })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
  })

  it('reports a callback that could not be finished at all', async () => {
    const auth = createFakeAuth({ socialProviders: ['google'] })
    auth.completeSignInRedirect.mockRejectedValueOnce(new Error('boom'))
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    renderApp('/auth/callback', { auth })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeInTheDocument()
    expect(error).toHaveBeenCalled()
  })

  it('opened with nothing to finish, goes to sign in, or into the app when already signed in', async () => {
    const out = createFakeAuth()
    const first = renderApp('/auth/callback', { auth: out })
    await waitFor(() => {
      expect(first.router.state.location.pathname).toBe('/sign-in')
    })
    first.unmount()
    const signedIn = renderApp('/auth/callback', { auth: createFakeAuth({ signedIn: true }) })
    await waitFor(() => {
      expect(signedIn.router.state.location.pathname).toBe('/app/train')
    })
  })

  it('says sign in is not available without Cognito', async () => {
    renderApp('/auth/callback', { auth: null })
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in is not available' })).toBeInTheDocument()
  })
})
