// How the app takes over a page the build prerendered (scripts/prerender.ts, src/main.tsx).
//
// One rule decides it: the app hydrates only a pristine visit to the page the build wrote, and
// renders anything else from scratch, as it did before there were prerendered pages. A render
// that depends on something the build cannot know and this module cannot default (the history
// state a redirect left behind) is not hydrated; what it can default (the visitor's saved theme,
// motion choice, stored session, the year) is read right after (hydration.ts).

/** The address without a trailing slash, as the build names its pages. */
export function normalizedPath(pathname: string): string {
  return pathname.length > 1 ? pathname.replace(/\/+$/, '') : pathname
}

/** React Router keeps a navigation's state under `usr` in the history entry; a reload keeps it. */
function retainedRouteState(historyState: unknown): boolean {
  if (typeof historyState !== 'object' || historyState === null) return false
  return (historyState as { usr?: unknown }).usr != null
}

/**
 * Whether the page in `container` was written for this very visit: its recorded address is the
 * one requested, and the browser holds no route state for it (an expired session or a finished
 * password reset leaves some, which the sign in page renders differently from the build's page).
 */
export function canHydratePrerendered(container: HTMLElement, pathname: string, historyState: unknown): boolean {
  const written = container.dataset['prerendered']
  return written !== undefined && written === normalizedPath(pathname) && !retainedRouteState(historyState)
}

/**
 * Every head tag the build wrote for a page (title, description, robots, Open Graph, Twitter,
 * canonical). A hydrated page adopts them; any other start removes them all first, so the tags
 * of the page the build wrote never stay beside those of the page the app renders, and the app
 * (the Seo component, and the signed in app's no index tag) owns every one from then on.
 */
export const PRERENDERED_HEAD =
  'title, meta[name="description"], meta[name="robots"], meta[property^="og:"], meta[name^="twitter:"], link[rel="canonical"]'

export function removePrerenderedHead(document: Document): void {
  for (const tag of document.head.querySelectorAll(PRERENDERED_HEAD)) tag.remove()
}
