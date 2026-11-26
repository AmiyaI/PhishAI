import type { RouteObject } from 'react-router'
import { routes } from '../app/routes.tsx'

/**
 * The shared helper most tests render with: the real route tree, with every lazily loaded route
 * (the signed in layout and each page, routes.tsx) already loaded, as a browser has them from an
 * earlier visit. A first visit, with each chunk downloaded on the render that needs it (late,
 * held, or failing), has its own tests (src/app/firstVisit.test.tsx, e2e/resilience.spec.ts).
 *
 * Why: a route's chunk is imported, transformed and evaluated the first time a test file renders
 * it, which takes most of that first render (about 160 of 200 ms on an idle machine, and seconds
 * under load). Left to the first render, that cost lands inside the first test's one second wait
 * for the page (`findBy*`), whichever test runs first, alone too: Codex's first round start that
 * timed out on "Loading" (#38). Loaded here, at import, it is no test's wait.
 */
function lazyLoads(list: readonly RouteObject[]): (() => Promise<unknown>)[] {
  return list.flatMap((route) => [...(typeof route.lazy === 'function' ? [route.lazy as () => Promise<unknown>] : []), ...lazyLoads(route.children ?? [])])
}
await Promise.all(lazyLoads(routes).map((load) => load()))

export { renderApp } from './appRender.tsx'
