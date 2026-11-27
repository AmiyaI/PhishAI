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
import { startHydration } from './site/hydration.ts'
import './styles/index.css'

installChunkReload()
// The coarse source the waitlist records, read before the router moves away from the arrival address.
rememberArrivalSource(window.location.search)

const container = document.getElementById('root')
if (!container) throw new Error('index.html is missing the #root element.')
// The build wrote this page's HTML into #root (scripts/prerender.ts) and named its address.
// Hydrate it when the page was written for this address; any other address (the 404 page, a
// path under /app) has nothing to hydrate, so the app renders it from scratch.
const prerenderedPath = container.dataset['prerendered']
const hydrating = prerenderedPath !== undefined && prerenderedPath === normalizedPath(window.location.pathname)
if (!hydrating) {
  // The build's head tags for a page the app renders from scratch: the app writes its own (scripts/prerender.ts).
  for (const tag of document.head.querySelectorAll('[data-seo]')) tag.remove()
}
const root = hydrating ? null : createRoot(container)

function normalizedPath(pathname: string): string {
  return pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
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

let config: AppConfig | null = null
try {
  config = parseEnv(import.meta.env)
} catch (error) {
  if (!(error instanceof ConfigError)) throw error
  // Fail closed: show what is misconfigured instead of running half configured.
  console.error(error)
  ;(root ?? createRoot(container)).render(<ConfigErrorScreen message={error.message} />)
}

if (config) {
  // Amplify is only downloaded when accounts are configured, and never before the first
  // render: the first session read fetches it (lazyAuth.ts), while public pages paint.
  const authConfig = config.auth
  const auth = authConfig ? lazyAuthService(async () => (await import('./auth/amplify.ts')).createAmplifyAuth(authConfig)) : null
  if (hydrating) {
    startHydration()
    await loadMatchedRoutes(routes)
  }
  const router = createBrowserRouter(routes)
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
  if (root) root.render(app)
  else hydrateRoot(container, app)
}
