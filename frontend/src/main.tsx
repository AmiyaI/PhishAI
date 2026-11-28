import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { createBrowserRouter, matchRoutes, type RouteObject } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { AppReady } from './app/AppReady.tsx'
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
import { clearTakenOver, endFirstLoad, endHydration, holdFirstLoad, markTakenOver, releaseFirstLoad, startHydration } from './site/hydration.ts'
import { canHydratePrerendered, fragmentIsWhereTheDocumentIs, keepScrollPosition, removePrerenderedHead } from './site/startup.ts'
import './styles/index.css'

// The app has begun: from here the app, not the bootstrap's timer (public/theme-init.js), owns data-first-load. The bound below is only for
// a start that is truly stuck; the app removes the attribute itself at the end of the takeover.
document.documentElement.dataset['appStarted'] = ''
window.setTimeout(() => {
  releaseFirstLoad()
}, 20_000)

installChunkReload()
// The coarse source the waitlist records, read before the router moves away from the arrival address.
rememberArrivalSource(window.location.search)

const container = document.getElementById('root')
if (!container) throw new Error('index.html is missing the #root element.')

/** The longest the static page waits for the optional code that replaces part of it (the landing page's sections). */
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

/**
 * Loads the lazily loaded routes the address matches before the first render, so the router
 * is ready at once and the first render is the page the build wrote, not a loading state.
 */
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
  endFirstLoad()
  removePrerenderedHead(document)
  createRoot(container).render(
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
  const auth = authConfig ? lazyAuthService(async () => (await import('./auth/amplify.ts')).createAmplifyAuth(authConfig)) : null
  // The static page stays until the tree that replaces it can be committed: the matched routes'
  // code is loaded first on either path, so the router is ready and the first commit is the page,
  // not an empty loading state in the place of the one the visitor is reading.
  const staticPage = container.hasChildNodes()
  // Over a static page the first render shows what the page shows, and the sections below the hero are
  // part of it: they and their code are in place before anything replaces the static ones.
  if (hydrate || staticPage) startHydration()
  if (hydrate || staticPage) {
    // The sections after the hero are optional: the static page already shows them, so the app waits for their code only up
    // to the bound, and one that fails (or is late) is met again by the page, which shows its own pending state or recovery.
    // Started first so it loads beside the route's own code, and settled here so a failure is never an unhandled rejection.
    const optional = within(PRELOAD_LIMIT_MS, preloadFirstRender(window.location.pathname)).then(
      () => null,
      (error: unknown) => ({ error }),
    )
    try {
      // The route's own code is not optional and has no bound: the static page is never replaced by anything less than the page
      // the route renders (the route's pending element is an empty screen). While it is pending the static page stays as it is,
      // and its links are ordinary anchors. A chunk that rejects goes to the recovery path below.
      await loadMatchedRoutes(routes)
      const failed = await optional
      if (failed) throw failed.error
    } catch (error) {
      // A chunk that cannot load is not fatal here: the router meets the same failure when it renders and shows the recovery screen.
      console.error(error)
      if (hydrate) endHydration()
      hydrate = false
    }
  }
  if (!hydrate) removePrerenderedHead(document)
  // A page with no static page to take over (the signed in app) has no first load to protect.
  if (!hydrate && !staticPage) endFirstLoad()
  const router = createBrowserRouter(routes)
  // The app does not scroll a page it takes over. Where the document is at its fragment's place the app keeps that section
  // there while the layout settles; anywhere else the router's own restoration is given the document's position.
  if (hydrate || staticPage) {
    const settle = fragmentIsWhereTheDocumentIs()
    markTakenOver(router.state.location.key, settle)
    if (!settle) {
      keepScrollPosition(router.state.location.key, window.scrollY)
      // The router's first scroll is to the address's fragment, and only a moment later to the position it was given. Both must be
      // instant (the first load's), so smooth scrolling waits until the position has been restored (FirstLoadEnd in the layout,
      // which runs right after the router's own scrolling) or, with no storage to restore from, a moment longer than that takes.
      holdFirstLoad()
      window.setTimeout(() => {
        releaseFirstLoad()
      }, 3000)
    }
  }
  const app = (
    <StrictMode>
      <AppReady />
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
        releaseFirstLoad()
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
