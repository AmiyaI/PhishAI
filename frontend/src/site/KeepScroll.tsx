import { useLayoutEffect, useState } from 'react'
import { chooseAnchor, headingsOf, layoutTop, LINE } from './scrollAnchor.ts'
import { forgetInputBeforeApp } from './visitorInput.ts'

/**
 * Where the visitor was in the static page when the app replaces it, put back once the replacement has committed: the content they
 * were reading, not the number. The static and the live page differ in height (the app switches the "why this matters" section
 * to its own layout), so the same number can show other content; the section heading they were under is found again in the live
 * page and put at the same distance from the top of the screen. A visitor at the very top, or with no heading to go by, gets the
 * number as before. One read right before the first commit, one write right after it, nothing tracked in between.
 *
 * Rendered after everything else at the root (src/main.tsx): the position is read while the app's first tree renders, and written
 * by this component's layout effect, which runs after the router's own (its scroll restoration scrolls a page it has no saved
 * position for to its top or fragment) and before the browser paints, so that jump is never seen. What remains: content inside a
 * section whose own layout differs (the "why this matters" section itself, where the live page pins the heading and the facts
 * move past it) is put at the same distance below its heading, not at the same fact, and a document that is shorter than the
 * position clamps it (docs/discoverability.md). `behavior: 'instant'` because the page's smooth scrolling
 * (styles/index.css) would otherwise glide there.
 */
export function KeepScroll() {
  const [at] = useState(() => {
    const left = window.scrollX
    const top = window.scrollY
    if (top === 0) return { left, top, anchor: null }
    const anchor = chooseAnchor(
      headingsOf(document).map(({ key, element }) => ({ key, top: layoutTop(element) })),
      window.innerHeight * LINE,
    )
    return { left, top, anchor }
  })
  useLayoutEffect(() => {
    let top = at.top
    if (at.anchor) {
      const same = headingsOf(document).find((heading) => heading.key === at.anchor?.key)
      if (same) top = layoutTop(same.element) + window.scrollY - at.anchor.top
    }
    // Always written, even where the document is still at that position: the router's own scroll (to the top, or to the fragment)
    // is a smooth glide under the page's scroll-behavior and has not moved the document yet; this write ends it.
    window.scrollTo({ left: at.left, top, behavior: 'instant' })
    // The visitor's input in the static page has been used (useScrollInput read it in this commit); the page's own listeners take over.
    forgetInputBeforeApp()
  }, [at])
  return null
}
