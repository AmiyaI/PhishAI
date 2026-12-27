import { useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { NavigationType, useLocation, useNavigationType } from 'react-router'
import { claimArrival, handOffFocus, placeFocus } from '../components/focusHandoff.ts'

/**
 * Moves focus to the new page when the path changes, once. The link that was pressed is gone
 * or no longer where the learner is, and a screen reader says nothing about a page that
 * replaced another unless focus lands in it: the page's first heading is focused (it is read
 * out), or the main region when the page has none yet (still loading). A page that already put
 * focus somewhere in the main region on its own (a round opening at its message heading) keeps
 * it, and so does a heading the page hands focus to itself (`data-focus-handoff`). The first
 * render of a page load is left to the browser; a layout that mounts because a navigation brought
 * the learner here (a link from a public page into the app) takes it as a route change, since the
 * link that was pressed went with the layout it was in. Returns what the layout's polite
 * status says: the heading of a page that loaded late when it could not take focus, and
 * nothing otherwise (a focused heading is read out itself).
 */
export function useRouteFocus(main: RefObject<HTMLElement | null>): string {
  const { pathname, hash } = useLocation()
  // A page load or a history step leaves focus to the browser; a link followed (push or replace) into a layout that was not mounted yet is a route change.
  const step = useNavigationType()
  const arrivedByNavigation = step !== NavigationType.Pop
  const previous = useRef<string | null>(arrivedByNavigation ? null : pathname)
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
    // A link to a place on the page (`#achievements`): the scroll to it is the navigation's. Focus still lands in the new page (its
    // heading is read out, and the link that was pressed is gone), but without scrolling, so it does not take the page away from the
    // place: now, and when the heading of a page still loading takes it later.
    let id = hash.slice(1)
    try {
      id = decodeURIComponent(id)
    } catch {
      // A malformed escape names the id as written.
    }
    // A step through the history puts the page back where it was, which is the router's too.
    const options: FocusOptions | undefined = id || step === NavigationType.Pop ? { preventScroll: true } : undefined
    const focusHeading = (heading: HTMLElement) => {
      // Headings of the signed in pages carry tabIndex -1 and no outline; any other still takes focus.
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      placeFocus(heading, options)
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
    placeFocus(region, options)
    const claim = claimArrival()
    const watch = new MutationObserver(() => {
      const heading = region.querySelector<HTMLElement>('h1')
      if (!heading) return
      watch.disconnect()
      // A screen that hands focus to its own heading for the action that led to it (useFocusHandoff) decides, and announces, itself.
      if (heading.hasAttribute('data-focus-handoff')) return
      if (!heading.hasAttribute('tabindex')) heading.tabIndex = -1
      if (document.activeElement !== heading && !handOffFocus(heading, claim, options)) setLate(heading.textContent)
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
  }, [pathname, hash, step, main])
  return late
}

/**
 * Moves focus to the section a followed link names (`/#faq`, `#password`), on this page or on the
 * one it opens, as the browser does for a plain link: the next Tab then goes on from there, and a
 * screen reader reads from there. The scroll is the router's. For the public pages, whose lists of
 * sections are links; call it after useRouteFocus, so that the section wins over the page's heading.
 */
export function useSectionFocus(main: RefObject<HTMLElement | null>): void {
  const { hash, key } = useLocation()
  const followed = useNavigationType() !== NavigationType.Pop
  useLayoutEffect(() => {
    if (!followed || hash === '') return
    const section = document.getElementById(hash.slice(1))
    if (!section || !main.current?.contains(section)) return
    if (!section.hasAttribute('tabindex')) section.tabIndex = -1
    placeFocus(section, { preventScroll: true })
  }, [followed, hash, key, main])
}
