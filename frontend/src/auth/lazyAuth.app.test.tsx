// The site with accounts configured, as main.tsx builds it: the auth implementation is
// fetched lazily, after the first render. Public pages paint without it; signed in pages
// wait for the session read, then behave as before.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/render.tsx'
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
})
