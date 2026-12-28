import { startTransition, StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppReady } from './app/AppReady.tsx'
import { AppErrorBoundary } from './app/AppErrorBoundary.tsx'
import { installChunkReload } from './app/chunkReload.ts'
import { AppProviders } from './app/AppProviders.tsx'
import { ConfigErrorScreen } from './app/ConfigErrorScreen.tsx'
import { createQueryClient } from './app/queryClient.ts'
import { loadFirstRender } from './app/preload.ts'
import { routesWith } from './app/routes.tsx'
import { lazyAuthService } from './auth/lazyAuth.ts'
import { ConfigError, parseEnv, socialProviders, type AppConfig } from './config/env.ts'
import { socialFeature } from './features/social/feature.tsx'
import { teamFeature } from './features/team/feature.ts'
import { rememberInvitation } from './features/team/invitationLink.ts'
import { rememberArrivalSource } from './features/waitlist/source.ts'
import { KeepScroll } from './site/KeepScroll.tsx'
import { removePrerenderedHead } from './site/staticPage.ts'
import './styles/index.css'

installChunkReload()
// The coarse source the waitlist records, read before the router moves away from the arrival address.
rememberArrivalSource(window.location.search)

// Teams, where the environment has them. The comparison is with the value the build writes in, so a build without it drops the
// feature's code altogether (e2e/team-off.spec.ts); parseEnv refuses any other value.
const team = import.meta.env.VITE_TEAM_MODE === 'on' ? teamFeature : null
// An invitation link carries its secret after the #: kept for this tab and taken out of the address before anything reads it.
if (team) rememberInvitation(window)

const container = document.getElementById('root')
if (!container) throw new Error('index.html is missing the #root element.')
// The public pages arrive as static HTML the build wrote into the root (scripts/prerender.ts): readable, with real links, and
// there until the app replaces it in one step. The app never hydrates it; React replaces the root's content at its first commit.
const staticPage = container.hasChildNodes()
const root = createRoot(container)

let config: AppConfig | null = null
try {
  config = parseEnv(import.meta.env)
} catch (error) {
  if (!(error instanceof ConfigError)) throw error
  // Fail closed: show what is misconfigured instead of running half configured.
  console.error(error)
  removePrerenderedHead(document)
  root.render(
    <>
      <AppReady />
      <ConfigErrorScreen message={error.message} />
    </>,
  )
}

if (config) {
  // Amplify is only downloaded when accounts are configured, and never before the first
  // render: the first session read fetches it (lazyAuth.ts), while public pages paint.
  const authConfig = config.auth
  const auth = authConfig ? lazyAuthService(async () => (await import('./auth/amplify.ts')).loadAmplifyAuth(authConfig)) : null
  // Google and Apple, where the environment offers them; without the variable the build drops the feature's code, as it does the
  // teams' (e2e/social-off.spec.ts). An invalid setting offers none and leaves password sign in alone (env.ts).
  const providers = socialProviders(authConfig)
  const social = import.meta.env.VITE_SOCIAL_SIGN_IN && providers.length > 0 ? socialFeature(providers) : null
  const routes = routesWith(team?.routes, social?.routes)
  if (staticPage) {
    // The static page stays until the app can replace it with the whole page: everything the first render needs (the route's
    // code, and what the page renders eagerly, such as the landing page's sections) is loaded first, however long that takes.
    // A chunk that fails to load does not hold the static page: the app starts anyway and meets the same failure in its first
    // render, which reaches the recovery screens (chunkReload.ts, RouteError).
    try {
      await loadFirstRender(routes, window.location)
    } catch (error) {
      console.error(error)
    }
  }
  // From here the app, not the build's tags, owns the head (the Seo component): the document keeps exactly one of each.
  // Every document the build writes has them, the shells of the signed in app and of the 404 page included.
  removePrerenderedHead(document)
  const router = createBrowserRouter(routes)
  // A transition: React renders the first tree in slices that yield to the browser, and the static page stays on screen until the
  // whole tree can be committed (nothing is committed in between), so the long task of one synchronous render is not there.
  startTransition(() => {
    root.render(
      <StrictMode>
        <AppReady />
        <AppErrorBoundary>
          <AppProviders
            apiUrl={config.apiUrl}
            siteUrl={config.siteUrl}
            environment={config.environment}
            signupMode={config.signupMode}
            team={team}
            social={social}
            auth={auth}
            queryClient={createQueryClient()}
          >
            <RouterProvider router={router} />
          </AppProviders>
        </AppErrorBoundary>
        {staticPage ? <KeepScroll /> : null}
      </StrictMode>,
    )
  })
}
