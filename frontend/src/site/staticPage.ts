// The static page: what the build wrote into each public page's document (scripts/prerender.ts), and what the app does
// to it when it replaces it (src/main.tsx).

/**
 * Every head tag the build wrote for a page (title, description, robots, Open Graph, Twitter, canonical). They are there for
 * readers that run no script. The app removes them all when it replaces the page, so the tags of the page the build wrote
 * never stay beside those of the page the app renders: React (the Seo component, and the signed in app's no index tag) owns
 * every one from then on, and the document has exactly one of each.
 */
export const PRERENDERED_HEAD =
  'title, meta[name="description"], meta[name="robots"], meta[property^="og:"], meta[name^="twitter:"], link[rel="canonical"]'

export function removePrerenderedHead(document: Document): void {
  for (const tag of document.head.querySelectorAll(PRERENDERED_HEAD)) tag.remove()
}
