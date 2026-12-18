import { render, screen, within } from '@testing-library/react'
import type { RouteObject } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { createFakeAuth } from '../test/fakeAuth.ts'
import { renderApp } from '../test/render.tsx'
import { AppErrorBoundary } from './AppErrorBoundary.tsx'
import { routes } from './routes.tsx'

// One page that fails to render: the landing page, as a component that throws would.
const failing = vi.hoisted(() => ({ landing: false }))
vi.mock('../features/landing/LandingPage.tsx', async (importOriginal) => {
  const original = await importOriginal<typeof import('../features/landing/LandingPage.tsx')>()
  return {
    LandingPage: () => {
      if (failing.landing) throw new TypeError("Cannot read properties of undefined (reading 'color')")
      return original.LandingPage()
    },
  }
})

afterEach(() => {
  failing.landing = false
})

function Throws(): never {
  throw new Error('render failed')
}

describe('error boundaries', () => {
  it('shows a branded page inside the site, with a way to recover, when a page fails to render', async () => {
    failing.landing = true
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    renderApp('/', { auth: createFakeAuth() })
    const main = await screen.findByRole('main')
    expect(within(main).getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeInTheDocument()
    expect(within(main).getByRole('button', { name: 'Reload the page' })).toBeInTheDocument()
    expect(within(main).getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
    // The site around it still works: its header and footer are there.
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(screen.getByRole('contentinfo')).toBeInTheDocument()
    // Nothing of React Router's default error screen.
    expect(screen.queryByText(/Unexpected Application Error/)).toBeNull()
    expect(screen.queryByText(/reading 'color'/)).toBeNull()
  })

  it('catches every page, public and signed in, below a boundary', () => {
    // Each top level route has its own boundary for a failing layout, and the pages below
    // it a boundary inside the layout, so the header and footer stay.
    const pages = (route: RouteObject): boolean =>
      route.errorElement !== undefined || (route.children ?? []).every((child) => pages(child))
    for (const route of routes) {
      expect(route.errorElement, String(route.path)).toBeDefined()
      expect(route.children?.every(pages), String(route.path)).toBe(true)
    }
  })

  it('shows the same branded page for an error outside the routes', () => {
    vi.spyOn(console, 'error').mockImplementation(() => undefined)
    render(
      <AppErrorBoundary>
        <Throws />
      </AppErrorBoundary>,
    )
    expect(screen.getByRole('main')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  })
})
