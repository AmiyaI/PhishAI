import { fragmentId } from '../features/landing/settledScroll.ts'

// How the app takes over a page the build prerendered (scripts/prerender.ts, src/main.tsx).
//
// One rule decides it: the app hydrates only a pristine visit to the page the build wrote, and
// renders anything else from scratch, as it did before there were prerendered pages. A render
// that depends on something the build cannot know and this module cannot default (the history
// state a redirect left behind) is not hydrated; what it can default (the visitor's saved theme,
// motion choice, stored session, the year) is read right after (hydration.ts).

/** React Router keeps a navigation's state under `usr` in the history entry; a reload keeps it. */
function retainedRouteState(historyState: unknown): boolean {
  if (typeof historyState !== 'object' || historyState === null) return false
  return (historyState as { usr?: unknown }).usr != null
}

/**
 * Whether the page in `container` was written for this very visit: its recorded address is exactly
 * the one requested (a page has one spelling, pages.ts), and the browser holds no route state for it (an expired session or a finished
 * password reset leaves some, which the sign in page renders differently from the build's page).
 */
export function canHydratePrerendered(container: HTMLElement, pathname: string, historyState: unknown): boolean {
  const written = container.dataset['prerendered']
  return written !== undefined && written === pathname && !retainedRouteState(historyState)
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

/** Where React Router's scroll restoration keeps its saved positions (its documented default storage key). */
const SCROLL_POSITIONS = 'react-router-scroll-positions'

/**
 * The app does not scroll a page it takes over. The browser has already put the document where the address
 * (a fragment included) or the visitor's own scrolling left it, on real content, and the router's scroll
 * restoration, which scrolls a location it has no saved position for to its top or fragment, is given that
 * position as the saved one for the location, so what it restores is the number the document already has.
 * With storage blocked it cannot be given one and does what it always did.
 */
export function keepScrollPosition(locationKey: string, top: number): void {
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(SCROLL_POSITIONS) ?? '{}') as Record<string, number>
    saved[locationKey] = top
    window.sessionStorage.setItem(SCROLL_POSITIONS, JSON.stringify(saved))
  } catch {
    // Storage blocked or unreadable: the router's own behaviour stands.
  }
}

/**
 * Whether the document is where the address's fragment puts it, at the moment the app takes it over: the browser
 * has scrolled to the fragment's element (within the anchors' scroll margin and the layout still settling), or has
 * not yet (it does so as the page finishes loading, and the document is still at the top). Then the app keeps that
 * section in place while the layout above it settles. A visitor who is anywhere else is left where they are, and
 * the router is given that position to restore (keepScrollPosition). Nothing is guessed about who scrolled or when:
 * only where the document is now, compared with where the fragment is.
 */
export function fragmentIsWhereTheDocumentIs(): boolean {
  const id = fragmentId(window.location.hash)
  const element = id === null ? null : document.getElementById(id)
  if (!element) return false
  const margin = parseFloat(getComputedStyle(element).scrollMarginTop) || 0
  const target = element.getBoundingClientRect().top + window.scrollY - margin
  // Near the top counts as not yet there: the browser scrolls to a fragment as the page loads, and not always before the app starts.
  return Math.abs(window.scrollY - target) <= 150 || window.scrollY <= 150
}
