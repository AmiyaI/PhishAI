import type { QueryClient } from '@tanstack/react-query'
import { render, type RenderResult } from '@testing-library/react'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppProviders } from '../app/AppProviders.tsx'
import { createQueryClient } from '../app/queryClient.ts'
import { routes } from '../app/routes.tsx'
import type { AuthService } from '../auth/service.ts'
import { API_URL, SITE_URL } from './fixtures.ts'
import { mockMatchMedia } from './media.ts'

type Options = {
  /** Null renders the app with sign in unavailable, as when Cognito is not configured. */
  auth?: AuthService | null
  state?: unknown
}

/** Renders the real route tree and providers at a path, with the API mocked by MSW. */
export function renderApp(
  path: string,
  { auth = null, state }: Options = {},
): RenderResult & { router: ReturnType<typeof createMemoryRouter>; queryClient: QueryClient } {
  mockMatchMedia()
  const router = createMemoryRouter(routes, { initialEntries: [{ pathname: path, state }] })
  const queryClient = createQueryClient({ retry: false })
  const view = render(
    <AppProviders apiUrl={API_URL} siteUrl={SITE_URL} environment={{ name: 'prod', production: true }} auth={auth} queryClient={queryClient}>
      <RouterProvider router={router} />
    </AppProviders>,
  )
  return { ...view, router, queryClient }
}
