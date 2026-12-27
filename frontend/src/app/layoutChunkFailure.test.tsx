// A first visit whose signed in layout chunk cannot be downloaded (offline, or gone after a deploy):
// the app route's own boundary shows the standalone recovery page, and its reload tries again. The
// reload itself, in a real browser with the chunk back, is in e2e/resilience.spec.ts.
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/appRender.tsx'
// Home's own chunk is loaded already: the route waits for it beside the layout's, and its first import is not what this file tests (src/test/render.tsx says why).
import '../features/home/HomePage.tsx'

const layout = vi.hoisted(() => ({ attempts: 0 }))
vi.mock('../layout/AppLayout.tsx', () => {
  layout.attempts += 1
  throw new TypeError('Failed to fetch dynamically imported module: /assets/AppLayout.js')
})

describe('a signed in layout that cannot be downloaded', () => {
  it('shows the standalone recovery page, the page’s only main region, with a reload that tries again and a way home', async () => {
    const logged = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    // jsdom's location cannot reload: the page's own reload is replaced for this test (unstubbed after it).
    const reload = vi.fn()
    vi.stubGlobal('location', Object.assign(Object.create(Object.getPrototypeOf(window.location) as object) as Location, { href: window.location.href, reload }))
    renderApp('/app', { auth: createFakeAuth({ signedIn: true }) })
    const main = await screen.findByRole('main')
    expect(within(main).getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeInTheDocument()
    // Standalone: nothing of the layout that failed, nor of React Router's default error screen.
    expect(screen.getAllByRole('main')).toHaveLength(1)
    expect(screen.queryByRole('banner')).toBeNull()
    expect(screen.queryByText(/Unexpected Application Error/)).toBeNull()
    expect(screen.queryByRole('status', { name: 'Loading' })).toBeNull()
    expect(layout.attempts).toBeGreaterThan(0)
    // RouteError logs from a passive effect, which may flush after the recovery landmark appears.
    await waitFor(() => {
      expect(logged).toHaveBeenCalled()
    })
    expect(within(main).getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
    await userEvent.click(within(main).getByRole('button', { name: 'Reload the page' }))
    expect(reload).toHaveBeenCalledTimes(1)
  })
})
