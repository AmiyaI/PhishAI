import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { createBrowserRouter, matchRoutes, type RouteObject } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppErrorBoundary } from './app/AppErrorBoundary.tsx'
import { installChunkReload } from './app/chunkReload.ts'
import { AppProviders } from './app/AppProviders.tsx'
import { ConfigErrorScreen } from './app/ConfigErrorScreen.tsx'
import { createQueryClient } from './app/queryClient.ts'
import { routes } from './app/routes.tsx'
import { lazyAuthService } from './auth/lazyAuth.ts'
import { ConfigError, parseEnv, type AppConfig } from './config/env.ts'
import { rememberArrivalSource } from './features/waitlist/source.ts'
import { preloadFirstRender } from './app/preload.ts'
import { clearTakenOver, endHydration, markTakenOver, startHydration } from './site/hydration.ts'
import { canHydratePrerendered, fragmentIsWhereTheDocumentIs, keepScrollPosition, removePrerenderedHead } from './site/startup.ts'
import './styles/index.css'

installChunkReload()
// The coarse source the waitlist records, read before the router moves away from the arrival address.
rememberArrivalSource(window.location.search)

const container = document.getElementById('root')
if (!container) throw new Error('index.html is missing the #root element.')

/**
 * Loads the lazily loaded routes the address matches before the first render, so the router
 * is ready at once and the first render is the page the build wrote, not a loading state.
 */
/** The longest the static page waits for the code that replaces it. */
const PRELOAD_LIMIT_MS = 4000

/** The promise's result, or nothing once `limit` has passed (its work goes on). */
async function within<T>(limit: number, work: Promise<T>): Promise<T | undefined> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const late = new Promise<undefined>((resolve) => {
    timer = setTimeout(resolve, limit)
  })
  try {
    return await Promise.race([work, late])
  } finally {
    clearTimeout(timer)
  }
}

async function loadMatchedRoutes(list: RouteObject[]) {
  for (const match of matchRoutes(list, window.location) ?? []) {
    const route = match.route
    if (!route.lazy || typeof route.lazy !== 'function') continue
    const loaded = await route.lazy()
    Object.assign(route, { ...loaded, lazy: undefined })
  }
}

/*
 * How the app takes over (src/site/startup.ts has the rule): it hydrates the page the build wrote
 * only for a pristine visit to that page, and otherwise renders from scratch, removing the build's
 * head tags first so the app owns every one. Nothing below can leave the visitor without the app:
 * if the page's code cannot be loaded for hydration, the app renders from scratch exactly as it did
 * before there were prerendered pages, and a chunk that is really gone reaches the same recovery
 * screens (chunkReload.ts, RouteError) as it always has.
 */
let hydrate = canHydratePrerendered(container, window.location.pathname, window.history.state)

let config: AppConfig | null = null
try {
  config = parseEnv(import.meta.env)
} catch (error) {
  if (!(error instanceof ConfigError)) throw error
  // Fail closed: show what is misconfigured instead of running half configured.
  console.error(error)
  hydrate = false
  removePrerenderedHead(document)
  createRoot(container).render(<ConfigErrorScreen message={error.message} />)
}

if (config) {
  // Amplify is only downloaded when accounts are configured, and never before the first
  // render: the first session read fetches it (lazyAuth.ts), while public pages paint.
  const authConfig = config.auth
  const auth = authConfig ? lazyAuthService(async () => (await import('./auth/amplify.ts')).createAmplifyAuth(authConfig)) : null
  // The static page stays until the tree that replaces it can be committed: the matched routes'
  // code is loaded first on either path, so the router is ready and the first commit is the page,
  // not an empty loading state in the place of the one the visitor is reading.
  const staticPage = container.hasChildNodes()
  // Over a static page the first render shows what the page shows, and the sections below the hero are
  // part of it: they and their code are in place before anything replaces the static ones.
  if (hydrate || staticPage) startHydration()
  if (hydrate || staticPage) {
    try {
      // Bounded: a chunk that never arrives must not leave a readable page with inert controls. After the bound
      // the app starts anyway; what is still missing shows its own pending state, and a failure its recovery screen.
      await within(PRELOAD_LIMIT_MS, Promise.all([loadMatchedRoutes(routes), hydrate ? undefined : preloadFirstRender(window.location.pathname)]))
    } catch (error) {
      // A chunk that cannot load is not fatal here: the router meets the same failure when it renders and shows the recovery screen.
      console.error(error)
      if (hydrate) endHydration()
      hydrate = false
    }
  }
  if (!hydrate) removePrerenderedHead(document)
  const router = createBrowserRouter(routes)
  // The app does not scroll a page it takes over. Where the document is at its fragment's place the app keeps that section
  // there while the layout settles; anywhere else the router's own restoration is given the document's position.
  if (hydrate || staticPage) {
    const settle = fragmentIsWhereTheDocumentIs()
    markTakenOver(router.state.location.key, settle)
    if (!settle) keepScrollPosition(router.state.location.key, window.scrollY)
  }
  const app = (
    <StrictMode>
      <AppErrorBoundary>
        <AppProviders
          apiUrl={config.apiUrl}
          siteUrl={config.siteUrl}
          environment={config.environment}
          signupMode={config.signupMode}
          auth={auth}
          queryClient={createQueryClient()}
        >
          <RouterProvider router={router} />
        </AppProviders>
      </AppErrorBoundary>
    </StrictMode>
  )
  if (hydrate || staticPage) {
    // A visitor who navigates before the page has finished hydrating is past the page the build wrote, and from then on
    // every address is the app's own (Back to this one restores where the visitor was, as the router always did).
    const initialKey = router.state.location.key
    const stop = router.subscribe((state) => {
      if (state.navigation.state !== 'idle' || state.location.key !== initialKey) {
        endHydration()
        clearTakenOver()
        stop()
      }
    })
  }
  if (hydrate) {
    hydrateRoot(container, app)
  } else {
    createRoot(container).render(app)
  }
}
