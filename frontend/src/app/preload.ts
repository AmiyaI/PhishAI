import { loadBelowTheFold } from '../features/landing/belowTheFoldLoader.ts'

/**
 * The code a page's first render needs beyond its route's own chunk, loaded before anything replaces
 * the prerendered page, on both paths (hydrating it, or rendering from scratch over it; src/main.tsx):
 * the sections after the hero are a chunk of their own, but the static page already shows them, so they
 * must not be swapped for an empty placeholder while that chunk loads. The loader keeps the component, so
 * the first render uses it directly, with no lazy component or Suspense placeholder (belowTheFoldLoader.ts).
 * The wait is bounded by main.tsx: these sections are optional, unlike the route's own code.
 */
const FIRST_RENDER: Readonly<Record<string, () => Promise<unknown>>> = {
  '/': loadBelowTheFold,
}

export async function preloadFirstRender(pathname: string): Promise<void> {
  await FIRST_RENDER[pathname]?.()
}
