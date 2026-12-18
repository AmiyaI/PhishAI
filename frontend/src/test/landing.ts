/**
 * The landing page is a route chunk (routes.tsx), and its sections after the hero are a second
 * chunk it loads on demand (LandingPage.tsx, BelowTheFold.tsx). In a test the first import of each
 * also compiles its whole module graph, which on a loaded machine outlasts a query's default wait.
 * Loading both once before a file's tests keeps that cost out of every test: the app still loads
 * them lazily, now from the module cache, and the tests keep the default timeouts.
 */
export async function loadLandingChunks(): Promise<void> {
  await Promise.all([import('../features/landing/LandingPage.tsx'), import('../features/landing/BelowTheFold.tsx')])
}

/** How long a file may take to load the landing chunks before its first test (a cold compile). */
export const LANDING_CHUNKS_TIMEOUT = 60_000
