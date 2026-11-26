import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { footer } from '../features/landing/content.ts'
import { renderApp } from '../test/render.tsx'

describe('site header', () => {
  it('opens a menu that traps focus, closes on Escape and returns focus to the toggle', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const toggle = await screen.findByRole('button', { name: 'Open menu' })
    await userEvent.click(toggle)

    const menu = screen.getByRole('dialog', { name: 'Menu' })
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(menu).not.toHaveAttribute('inert')
    expect(document.body.style.overflow).toBe('hidden')
    expect(screen.getByRole('main').closest('[inert]')).not.toBeNull()

    const header = toggle.closest('header')?.parentElement
    if (!header) throw new Error('header container missing')
    for (let step = 0; step < 15; step++) {
      await userEvent.tab()
      expect(header.contains(document.activeElement)).toBe(true)
    }
    await userEvent.tab({ shift: true })
    expect(header.contains(document.activeElement)).toBe(true)

    await userEvent.keyboard('{Escape}')
    expect(screen.getByRole('button', { name: 'Open menu' })).toHaveFocus()
    expect(menu).toHaveAttribute('inert')
    expect(document.body.style.overflow).toBe('')
  })

  it('closes the menu after following a link', async () => {
    const { router } = renderApp('/', { auth: createFakeAuth() })
    await userEvent.click(await screen.findByRole('button', { name: 'Open menu' }))
    const menu = screen.getByRole('dialog', { name: 'Menu' })
    await userEvent.click(within(menu).getByRole('link', { name: 'Sign in' }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/sign-in')
    })
    expect(menu).toHaveAttribute('inert')
  })

  it('marks the current app page', async () => {
    renderApp('/app/analyze', { auth: createFakeAuth({ signedIn: true }) })
    const nav = await screen.findByRole('navigation', { name: 'App' })
    expect(within(nav).getByRole('link', { name: 'Analyze' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Home' })).not.toHaveAttribute('aria-current')
  })

  it('marks Home as the current page during a round, which has no entry of its own', async () => {
    renderApp('/app/round', { auth: createFakeAuth({ signedIn: true }) })
    const nav = await screen.findByRole('navigation', { name: 'App' })
    expect(within(nav).getByRole('link', { name: 'Home' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Review' })).not.toHaveAttribute('aria-current')
  })

  it('offers the app instead of sign in to a signed in visitor', async () => {
    renderApp('/', { auth: createFakeAuth({ signedIn: true }) })
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(await within(nav).findByRole('link', { name: 'Open the app' })).toHaveAttribute('href', '/app')
  })

  it('has a skip link to the main content', async () => {
    renderApp('/privacy')
    const skip = await screen.findByRole('link', { name: 'Skip to content' })
    expect(skip).toHaveAttribute('href', '#main')
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main')
  })

  it('offers the animation control as the second keyboard stop, besides the one in the footer', async () => {
    renderApp('/privacy')
    await screen.findByRole('link', { name: 'Skip to content' })
    const user = userEvent.setup()
    await user.tab()
    expect(screen.getByRole('link', { name: 'Skip to content' })).toHaveFocus()
    await user.tab()
    const early = screen.getAllByRole('button', { name: 'Pause animations' })
    expect(early).toHaveLength(2)
    expect(early[0]).toHaveFocus()
    await user.keyboard('{Enter}')
    // Both controls follow the one setting; only the pressed one announces it.
    expect(screen.getAllByRole('button', { name: 'Play animations' })).toHaveLength(2)
    expect(screen.getAllByRole('status').filter((status) => status.textContent === 'Animations paused.')).toHaveLength(1)
    await user.keyboard('{Enter}')
  })

  it('announces a change once, whichever control was used before', async () => {
    renderApp('/privacy')
    await screen.findByRole('link', { name: 'Skip to content' })
    const user = userEvent.setup()
    const [early, footer] = screen.getAllByRole('button', { name: 'Pause animations' })
    if (!early || !footer) throw new Error('two controls expected')
    await user.click(early)
    await user.click(footer)
    // One live region for the setting, so the second change is not read out by both controls.
    const said = screen.getAllByRole('status').filter((status) => /^Animations (paused|playing)\.$/.test(status.textContent))
    expect(said.map((status) => status.textContent)).toEqual(['Animations playing.'])
  })
})

describe('pages', () => {
  it('shows a branded 404 with a way back', async () => {
    renderApp('/no-such-page')
    expect(await screen.findByRole('heading', { level: 1, name: 'This link leads nowhere' })).toBeInTheDocument()
    expect(screen.getByText('/no-such-page')).toBeInTheDocument()
    expect(within(screen.getByRole('main')).getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  })

  it.each([
    ['/privacy', 'Privacy'],
    ['/terms', 'Terms'],
  ])('renders %s', async (path, title) => {
    renderApp(path)
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeInTheDocument()
    const legal = screen.getByRole('navigation', { name: 'Legal' })
    expect(within(legal).getByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '/privacy')
    expect(within(legal).getByRole('link', { name: 'Terms' })).toHaveAttribute('href', '/terms')
  })

  it('sends the old training address to Home', async () => {
    const { router } = renderApp('/app/train', { auth: createFakeAuth({ signedIn: true }) })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/app')
    })
  })
})

describe('footer', () => {
  it.each([
    ['/', false],
    ['/sign-in', false],
    ['/privacy', false],
    ['/terms', false],
    ['/no-such-page', false],
    ['/app', true],
    ['/app/analyze', true],
    ['/app/progress', true],
  ])('on %s says the named companies are not affiliated and links the legal pages', async (path, signedIn) => {
    renderApp(path, { auth: createFakeAuth({ signedIn }) })
    await screen.findByRole('heading', { level: 1 })
    const contentinfo = screen.getByRole('contentinfo')
    expect(within(contentinfo).getByText(footer.notice)).toBeInTheDocument()
    const legal = within(contentinfo).getByRole('navigation', { name: 'Legal' })
    expect(within(legal).getByRole('link', { name: 'Terms' })).toHaveAttribute('href', '/terms')
  })

  it('states the notice plainly', () => {
    expect(footer.notice).toMatch(/not affiliated with or endorsed by the companies named in its training scenarios/)
    expect(footer.notice).toMatch(/names and logos belong to their owners/i)
    expect(footer.notice).toMatch(/domains and addresses in examples are illustrative/i)
    // Logos are shown, so their source is named, as Simple Icons asks.
    expect(footer.notice).toMatch(/Logos come from Simple Icons/)
  })
})
