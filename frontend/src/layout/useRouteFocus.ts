import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { useLocation } from 'react-router'
import { claimArrival, handOffFocus, placeFocus } from '../components/focusHandoff.ts'

/**
 * Moves focus to the new page when the path changes, once. The link that was pressed is gone
 * or no longer where the learner is, and a screen reader says nothing about a page that
 * replaced another unless focus lands in it: the page's first heading is focused (it is read
 * out), or the main region when the page has none yet (still loading). A page that already put
 * focus somewhere in the main region on its own (a round opening at its message heading) keeps
 * it, and so does a heading the page hands focus to itself (`data-focus-handoff`). The first
 * render, which is a page load, is left to the browser. Returns what the layout's polite
 * status says: the heading of a page that loaded late when it could not take focus, and
 * nothing otherwise (a focused heading is read out itself).
 */
export function useRouteFocus(main: RefObject<HTMLElement | null>): string {
  const { pathname } = useLocation()
  const previous = useRef(pathname)
  /** The late heading this navigation could not focus, said for it only: cleared once another navigation supersedes it. */
  const [late, setLate] = useState<string>('')
  // In the commit that shows the new page, so nothing (a screen reader, a test) sees focus left behind on the old one.
  useLayoutEffect(() => {
    if (previous.current === pathname) return
    previous.current = pathname
    const region = main.current
    if (!region) return
    const active = document.activeElement
    if (active && active !== region && region.contains(active)) return
    const focusHeading = (heading: HTMLElement) => {
      // Headings of the signed in pages carry tabIndex -1 and no outline; any other still takes focus.
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      placeFocus(heading)
    }
    const heading = region.querySelector<HTMLElement>('h1')
    if (heading) {
      focusHeading(heading)
      return
    }
    // Still loading: main holds focus for now, placed there by the app, and the route change's
    // claim is taken at that moment (an arrival, focusHandoff.ts). The heading takes focus once
    // the page has one, only for that claim: a learner who moved on keeps focus (also one who
    // went back to main with Skip to content), and so does one who pressed anything meanwhile,
    // even a control that moves no focus; the heading is announced to them instead.
    placeFocus(region)
    const claim = claimArrival()
    const watch = new MutationObserver(() => {
      const heading = region.querySelector<HTMLElement>('h1')
      if (!heading) return
      watch.disconnect()
      // A screen that hands focus to its own heading for the action that led to it (useFocusHandoff) decides, and announces, itself.
      if (heading.hasAttribute('data-focus-handoff')) return
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      if (document.activeElement !== heading && !handOffFocus(heading, claim)) setLate(heading.textContent)
    })
    watch.observe(region, { childList: true, subtree: true })
    const stop = setTimeout(() => {
      watch.disconnect()
    }, 10_000)
    return () => {
      clearTimeout(stop)
      watch.disconnect()
      // The next navigation supersedes this one: what it had to say goes with it.
      setLate('')
    }
  }, [pathname, main])
  return late
}
