/**
 * The code a page's first render needs beyond its route's own chunk, loaded before anything replaces
 * the prerendered page when the app renders from scratch over it (src/main.tsx): the sections after
 * the hero are a chunk of their own (LandingPage.tsx loads it once the first screen has painted), but
 * the static page already shows them, so they must not be swapped for an empty placeholder while that
 * chunk loads. The hydrating path needs no such step: a section whose code has not arrived keeps its
 * static HTML until it does.
 */
const FIRST_RENDER: Readonly<Record<string, () => Promise<unknown>>> = {
  '/': () => import('../features/landing/BelowTheFold.tsx'),
}

export async function preloadFirstRender(pathname: string): Promise<void> {
  await FIRST_RENDER[pathname]?.()
}
