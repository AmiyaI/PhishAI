// Hydrating what the build prerendered must produce the markup the build wrote, attributes included.
// A production build does not report an attribute that differs (React does not repair one either), so
// this runs the real prerender and the real hydration against the development build of React, which
// reports every difference as an error: a mismatch fails here, not silently in the browser.
import { act } from '@testing-library/react'
import { StrictMode } from 'react'
import { AppReady } from '../app/AppReady.tsx'
import { hydrateRoot, type Root } from 'react-dom/client'
import { createBrowserRouter, matchRoutes, type RouteObject } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppProviders } from '../app/AppProviders.tsx'
import { createQueryClient } from '../app/queryClient.ts'
import { routes } from '../app/routes.tsx'
import type { AppConfig } from '../config/env.ts'
import { endHydration, startHydration } from '../site/hydration.ts'
import { API_URL, SITE_URL } from '../test/fixtures.ts'
import { mockMatchMedia } from '../test/media.ts'
import { renderPage } from './entry.tsx'

const CONFIG: AppConfig = {
  apiUrl: API_URL,
  siteUrl: SITE_URL,
  audioMediaOrigins: ['https://audio.phishai.test'],
  environment: { name: 'prod', production: true },
  auth: null,
  signupMode: 'open',
}

/** The lazily loaded routes the address matches, loaded before the first render, as src/main.tsx does. */
async function loadMatchedRoutes(list: RouteObject[]) {
  for (const match of matchRoutes(list, window.location) ?? []) {
    const route = match.route
    if (!route.lazy || typeof route.lazy !== 'function') continue
    const loaded = await route.lazy()
    Object.assign(route, { ...loaded, lazy: undefined })
  }
}

let container: HTMLElement
let root: Root | null = null

beforeEach(() => {
  mockMatchMedia({})
  // The landing page watches its sections come into view.
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      observe() {
        return undefined
      }
      unobserve() {
        return undefined
      }
      disconnect() {
        return undefined
      }
      takeRecords() {
        return []
      }
    },
  )
  container = document.createElement('div')
  container.id = 'root'
  document.body.append(container)
})

afterEach(() => {
  act(() => {
    root?.unmount()
  })
  root = null
  container.remove()
  endHydration()
  window.history.replaceState(null, '', '/')
})

describe('hydrating a prerendered page', () => {
  // The landing page is hydrated in a real browser against the same development build (e2e/hydration-dev.spec.ts):
  // its sections render a second Router context that a server and a client renderer in one jsdom process cannot share.
  it.each(['/privacy', '/terms', '/sign-in', '/sign-up'])('%s hydrates with no mismatch of any kind', async (path) => {
    // The build renders in Node, where there is no window; this test renders in jsdom, so it says what Node would.
    startHydration()
    const html = await renderPage(path, CONFIG)
    expect(html).not.toMatch(/<[a-z][^>]* style="/)
    container.innerHTML = html
    const heading = container.querySelector('h1')
    window.history.replaceState(null, '', path)

    const problems: unknown[] = []
    const logged = vi.spyOn(console, 'error').mockImplementation((...args: unknown[]) => {
      problems.push(args)
    })
    await loadMatchedRoutes(routes)
    const router = createBrowserRouter(routes)
    await act(async () => {
      root = hydrateRoot(
        container,
        <StrictMode>
          <AppReady />
          <AppProviders apiUrl={CONFIG.apiUrl} siteUrl={CONFIG.siteUrl} environment={CONFIG.environment} signupMode={CONFIG.signupMode} auth={null} queryClient={createQueryClient()}>
            <RouterProvider router={router} />
          </AppProviders>
        </StrictMode>,
        { onRecoverableError: (error) => problems.push(error) },
      )
      // The sections of the landing page hydrate when their chunk arrives.
      await new Promise((resolve) => setTimeout(resolve, 200))
    })
    logged.mockRestore()
    // The one warning that comes of rendering to HTML and hydrating in the same process (the test's setup, not the page).
    const reported = problems.filter((problem) => !String(Array.isArray(problem) ? problem[0] : problem).includes('multiple renderers concurrently'))
    expect(reported.map((problem) => String(Array.isArray(problem) ? problem[0] : problem).slice(0, 3000))).toEqual([])
    // Hydration kept the page: the same elements, not a client render beside them.
    expect(container.querySelectorAll('h1')).toHaveLength(1)
    expect(container.querySelector('h1')).toBe(heading)
  })
})
