import { useLayoutEffect, useState } from 'react'

/**
 * Where the visitor was in the static page when the app replaces it, put back once the replacement has committed.
 *
 * Rendered after everything else at the root (src/main.tsx), so one read and one write bracket the first commit and nothing
 * else: the position is read while the app's first tree renders (right before its commit), and written by this component's
 * layout effect, which runs after the router's own (its scroll restoration scrolls a page it has no saved position for to its
 * top or fragment) and before the browser paints, so that jump is never seen. Nothing is tracked about how the visitor got
 * there. The live page's layout can differ from the static one, so the same number may show different content, and a document
 * shorter than the position clamps it; both are accepted (docs/discoverability.md). After this the app's scrolling is its own.
 * `behavior: 'instant'` because the page's own smooth scrolling (styles/index.css) would otherwise glide there.
 */
export function KeepScroll() {
  const [at] = useState(() => ({ left: window.scrollX, top: window.scrollY }))
  useLayoutEffect(() => {
    // Always written, even where the document is still at that position: the router's own scroll (to the top, or to the fragment)
    // is a smooth glide under the page's scroll-behavior and has not moved the document yet; this write ends it.
    window.scrollTo({ left: at.left, top: at.top, behavior: 'instant' })
  }, [at])
  return null
}
