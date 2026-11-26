import type { QueryClient } from '@tanstack/react-query'
import { render, type RenderResult } from '@testing-library/react'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppProviders } from '../app/AppProviders.tsx'
import { createQueryClient } from '../app/queryClient.ts'
import { routes } from '../app/routes.tsx'
// The signed in layout is a lazily loaded route (routes.tsx); loaded here once, as a browser would
// have it from an earlier visit, so a test's first signed in render does not also wait for its import.
import '../layout/AppLayout.tsx'
import type { AuthService } from '../auth/service.ts'
import type { SignupMode } from '../config/env.ts'
import { API_URL, SITE_URL } from './fixtures.ts'
import { mockMatchMedia } from './media.ts'

type Options = {
  /** Null renders the app with sign in unavailable, as when Cognito is not configured. */
  auth?: AuthService | null
  state?: unknown
  /** The environment's sign up mode; open unless a test is about the waitlist. */
  signupMode?: SignupMode
}

/** Renders the real route tree and providers at a path, with the API mocked by MSW. */
export function renderApp(
  path: string,
  { auth = null, state, signupMode = 'open' }: Options = {},
): RenderResult & { router: ReturnType<typeof createMemoryRouter>; queryClient: QueryClient } {
  mockMatchMedia()
  const router = createMemoryRouter(routes, { initialEntries: [{ pathname: path, state }] })
  const queryClient = createQueryClient({ retry: false })
  const view = render(
    <AppProviders
      apiUrl={API_URL}
      siteUrl={SITE_URL}
      environment={{ name: 'prod', production: true }}
      signupMode={signupMode}
      auth={auth}
      queryClient={queryClient}
    >
      <RouterProvider router={router} />
    </AppProviders>,
  )
  return { ...view, router, queryClient }
}
