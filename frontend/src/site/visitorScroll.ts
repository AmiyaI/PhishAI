/*
 * Whether the visitor has scrolled since the page loaded, and where to, recorded from the earliest
 * moment by public/theme-init.js (a scroll counts when the visitor's own input came just before it,
 * so the browser's own jump to a fragment does not). This is the one record every scroll controller
 * of a page honours: the one that keeps the visitor's place through hydration (SiteLayout) and the
 * one that holds a fragment's section while the sections after the hero arrive (settledScroll.ts).
 * A visitor who returned to the top decided that too: top 0 is a position like any other.
 */
export type VisitorScroll = { scrolled: boolean; top: number }

declare global {
  // Set by public/theme-init.js; absent in tests and under the dev server's raw page.
  var __phishaiVisitor: VisitorScroll | undefined
}

export function visitorScrolled(): VisitorScroll {
  return typeof window === 'undefined' ? { scrolled: false, top: 0 } : (window.__phishaiVisitor ?? { scrolled: false, top: 0 })
}
