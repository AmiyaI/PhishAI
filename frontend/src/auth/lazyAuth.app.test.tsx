// The site with accounts configured, as main.tsx builds it: the auth implementation is
// fetched lazily, after the first render. Public pages paint without it; signed in pages
// wait for the session read, then behave as before.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/render.tsx'
import { AuthError, LOAD_FAILED_MESSAGE } from './errors.ts'
import { lazyAuthService } from './lazyAuth.ts'
import type { AuthService } from './service.ts'

/** A lazily loaded auth whose implementation arrives only when the test says so. */
function heldAuth(real: AuthService) {
  let arrive: () => void = () => undefined
  const arrived = new Promise<void>((resolve) => {
    arrive = resolve
  })
  let asked = false
  const auth = lazyAuthService(async () => {
    asked = true
    await arrived
    return real
  })
  return { auth, arrive, asked: () => asked }
}

const LOADED = { timeout: 5000 }

describe('auth loaded after the first render', () => {
  it('paints a public page before the auth code arrives, then reads the session', async () => {
    const real = createFakeAuth({ signedIn: false })
    const held = heldAuth(real)
    renderApp('/privacy', { auth: held.auth })
    expect(await screen.findByRole('heading', { level: 1, name: 'Privacy' }, LOADED)).toBeInTheDocument()
    await waitFor(() => {
      expect(held.asked()).toBe(true)
    })
    expect(real.getCurrentUser).not.toHaveBeenCalled()
    held.arrive()
    await waitFor(() => {
      expect(real.getCurrentUser).toHaveBeenCalled()
    })
    expect(screen.getAllByRole('link', { name: 'Sign in' })).not.toHaveLength(0)
  })

  it('holds a deep link to the app in its loading state until the session is read', async () => {
    const real = createFakeAuth({ signedIn: true })
    const held = heldAuth(real)
    const { router } = renderApp('/app/progress', { auth: held.auth })
    expect(await screen.findByRole('status', { name: 'Checking your session' })).toBeInTheDocument()
    // Not sent to sign in while the code is on its way.
    expect(router.state.location.pathname).toBe('/app/progress')
    held.arrive()
    expect(await screen.findByRole('navigation', { name: 'App' }, LOADED)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app/progress')
  })

  it('sends a signed out visitor on a deep link to sign in once the session is read', async () => {
    const held = heldAuth(createFakeAuth({ signedIn: false }))
    const { router } = renderApp('/app/train', { auth: held.auth })
    expect(await screen.findByRole('status', { name: 'Checking your session' })).toBeInTheDocument()
    held.arrive()
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/sign-in')
    })
  })

  it('signs out through the lazily loaded code', async () => {
    const real = createFakeAuth({ signedIn: true })
    const held = heldAuth(real)
    held.arrive()
    const { router } = renderApp('/app/progress', { auth: held.auth })
    const nav = await screen.findByRole('navigation', { name: 'App' }, LOADED)
    await userEvent.click(within(nav).getByRole('button', { name: 'Sign out' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/')
    })
    expect(real.signOut).toHaveBeenCalledOnce()
  })

  it('shows the account link a stored session suggests while the session is read', async () => {
    window.localStorage.setItem('CognitoIdentityServiceProvider.client.LastAuthUser', 'sub-dana')
    try {
      const held = heldAuth(createFakeAuth({ signedIn: true }))
      renderApp('/privacy', { auth: held.auth })
      expect((await screen.findAllByRole('link', { name: 'Open the app' }, LOADED)).length).toBeGreaterThan(0)
      expect(screen.queryByRole('link', { name: 'Sign in' })).toBeNull()
      held.arrive()
      expect((await screen.findAllByRole('link', { name: 'Open the app' })).length).toBeGreaterThan(0)
    } finally {
      window.localStorage.clear()
    }
  })

  describe('when the auth code cannot be fetched', () => {
    const failing = () => lazyAuthService(() => Promise.reject(new TypeError('Failed to fetch dynamically imported module')))

    it('keeps public pages working and signs the visitor out without touching stored tokens', async () => {
      window.localStorage.setItem('CognitoIdentityServiceProvider.client.sub.accessToken', 'token')
      try {
        renderApp('/privacy', { auth: failing() })
        expect(await screen.findByRole('heading', { level: 1, name: 'Privacy' }, LOADED)).toBeInTheDocument()
        expect(window.localStorage.getItem('CognitoIdentityServiceProvider.client.sub.accessToken')).toBe('token')
      } finally {
        window.localStorage.clear()
      }
    })

    it.each(['/sign-in', '/sign-up', '/confirm', '/forgot-password'])('%s offers a reload instead of a retry', async (path) => {
      renderApp(path, { auth: failing() })
      expect(await screen.findByRole('heading', { level: 1, name: 'Sign in could not load' }, LOADED)).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Reload the page' })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /sign in|create account|continue/i })).toBeNull()
    })

    it('shows the recovery on a protected route, never the protected content, and does not redirect', async () => {
      const { router } = renderApp('/app/progress', { auth: failing() })
      expect(await screen.findByRole('button', { name: 'Reload the page' }, LOADED)).toBeInTheDocument()
      expect(screen.queryByRole('navigation', { name: 'App' })).toBeNull()
      expect(router.state.location.pathname).toBe('/app/progress')
    })

    it('replaces the form with the reload when a submit finds the code missing', async () => {
      const real = createFakeAuth({ signedIn: false })
      real.signIn.mockRejectedValue(new AuthError('load-failed', LOAD_FAILED_MESSAGE))
      renderApp('/sign-in', { auth: real })
      await userEvent.type(await screen.findByLabelText('Email', undefined, LOADED), 'dana@example.com')
      await userEvent.type(screen.getByLabelText('Password'), 'correct horse battery')
      real.getCurrentUser.mockRejectedValue(new AuthError('load-failed', LOAD_FAILED_MESSAGE))
      await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
      expect(await screen.findByRole('button', { name: 'Reload the page' }, LOADED)).toBeInTheDocument()
    })
  })
})
