import type { QueryClient } from '@tanstack/react-query'
import { render, type RenderResult } from '@testing-library/react'
import { createMemoryRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppProviders } from '../app/AppProviders.tsx'
import { createQueryClient } from '../app/queryClient.ts'
import { routesWith } from '../app/routes.tsx'
import type { AuthService } from '../auth/service.ts'
import type { SignupMode } from '../config/env.ts'
import { socialFeature } from '../features/social/feature.tsx'
import type { SocialProvider } from '../auth/redirect.ts'
import type { TeamFeature } from '../site/teamFeature.ts'
import { API_URL, SITE_URL } from './fixtures.ts'
import { mockMatchMedia } from './media.ts'

type Options = {
  /** Null renders the app with sign in unavailable, as when Cognito is not configured. */
  auth?: AuthService | null
  state?: unknown
  /** The environment's sign up mode; open unless a test is about the waitlist. */
  signupMode?: SignupMode
  /** Team mode's parts of the site; off, as in every environment today, unless a test is about teams. */
  team?: TeamFeature | null
  /** The providers a person can sign in with besides a password; none, as in every environment today, unless a test is about them. */
  social?: readonly SocialProvider[]
}

/**
 * Renders the real route tree and providers at a path, with the API mocked by MSW. Imported from
 * here, the lazily loaded routes (the signed in layout and every page) load on the render that
 * first needs them, as on a first visit (src/app/firstVisit.test.tsx); most tests use
 * `render.tsx`, which has them loaded already, as a returning browser does.
 */
export function renderApp(
  path: string,
  { auth = null, state, signupMode = 'open', team = null, social: providers = [] }: Options = {},
): RenderResult & { router: ReturnType<typeof createMemoryRouter>; queryClient: QueryClient } {
  mockMatchMedia()
  const social = providers.length > 0 ? socialFeature(providers) : null
  const router = createMemoryRouter(routesWith(team?.routes, social?.routes), { initialEntries: [{ pathname: path, state }] })
  const queryClient = createQueryClient({ retry: false })
  const view = render(
    <AppProviders
      apiUrl={API_URL}
      siteUrl={SITE_URL}
      environment={{ name: 'prod', production: true }}
      signupMode={signupMode}
      team={team}
      social={social}
      auth={auth}
      queryClient={queryClient}
    >
      <RouterProvider router={router} />
    </AppProviders>,
  )
  return { ...view, router, queryClient }
}
