import { matchRoutes, type RouteObject } from 'react-router'
import { loadBelowTheFold } from '../features/landing/belowTheFoldLoader.ts'

/**
 * What a route renders eagerly in its first screen beyond its own chunk: the landing page's sections after the hero are a chunk
 * of their own, but the first render shows them (the static page does), so they are loaded before it. The loader keeps the
 * component, so the first render uses it directly, with no lazy component or Suspense placeholder (belowTheFoldLoader.ts).
 */
const EAGER: Readonly<Record<string, () => Promise<unknown>>> = {
  '/': loadBelowTheFold,
}

/** Loads the lazily loaded routes the address matches, and keeps them on the route objects so the router is ready at once. */
async function loadMatchedRoutes(list: RouteObject[], location: { pathname: string }): Promise<void> {
  for (const match of matchRoutes(list, location) ?? []) {
    const route = match.route
    if (!route.lazy || typeof route.lazy !== 'function') continue
    const loaded = await route.lazy()
    Object.assign(route, { ...loaded, lazy: undefined })
  }
}

/**
 * Loads everything the first render of the page at `location` needs, so that render commits the whole page, never a pending
 * placeholder in place of the static one: the matched routes' code and the page's eager chunks, together. There is no time
 * bound: while this is pending the static page stays. It rejects if any of it fails to load.
 */
export async function loadFirstRender(list: RouteObject[], location: { pathname: string }): Promise<void> {
  await Promise.all([loadMatchedRoutes(list, location), EAGER[location.pathname]?.()])
}
