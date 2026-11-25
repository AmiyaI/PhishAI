import { useEffect, useRef, type RefObject } from 'react'
import { useLocation } from 'react-router'

/**
 * Moves focus to the new page when the path changes, once. The link that was pressed is gone
 * or no longer where the learner is, and a screen reader says nothing about a page that
 * replaced another unless focus lands in it: the page's first heading is focused (it is read
 * out), or the main region when the page has none yet (still loading). A page that already put
 * focus somewhere in the main region on its own (a round opening at its message heading) keeps
 * it, and the first render, which is a page load, is left to the browser.
 */
export function useRouteFocus(main: RefObject<HTMLElement | null>) {
  const { pathname } = useLocation()
  const previous = useRef(pathname)
  useEffect(() => {
    if (previous.current === pathname) return
    previous.current = pathname
    const region = main.current
    if (!region) return
    const active = document.activeElement
    if (active && active !== region && region.contains(active)) return
    const heading = region.querySelector<HTMLElement>('h1')
    if (heading) {
      // Headings of the signed in pages carry tabIndex -1 and no outline; any other still takes focus.
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      heading.focus()
    } else {
      region.focus()
    }
  }, [pathname, main])
}
