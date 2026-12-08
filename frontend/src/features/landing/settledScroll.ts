import { useContext, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { UNSAFE_DataRouterStateContext, useLocation } from 'react-router'
import { scrolledBeforeApp } from '../../site/visitorInput.ts'

/**
 * The element id an address fragment names, decoded as the browser decodes it. A fragment
 * that is not valid percent encoding (`/#%`) is looked up as written instead of throwing,
 * as browsers do.
 */
export function fragmentId(hash: string): string | null {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash
  if (raw === '') return null
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

/**
 * The scroll position the router restores for the current navigation: Back, Forward or a
 * reload of an entry it has seen (<ScrollRestoration />), or null for a fresh navigation,
 * which scrolls to the fragment or the top instead. React Router keeps this in its state;
 * reading it from there means the page follows the router's own decision.
 */
export function useRestoredScroll(): number | null {
  const position = useContext(UNSAFE_DataRouterStateContext)?.restoreScrollPosition
  return typeof position === 'number' ? position : null
}

/** How long the layout must be still before the page stops holding a position, and the longest it holds one. */
export const SETTLE_QUIET_MS = 800
export const SETTLE_LIMIT_MS = 5000

/** Anything the visitor does to scroll themselves ends the hold at once. The same events are noted in public/theme-init.js before the app exists. */
const INPUT_EVENTS = ['wheel', 'touchstart', 'pointerdown', 'keydown'] as const

/**
 * Whether the visitor has scrolled themselves since the current navigation began. The
 * sections after the hero arrive in a chunk of their own, possibly seconds after the page
 * was shown, so this is tracked by the page that waits for them, from the moment it
 * mounts; useSettledScroll cannot see input that happened before it exists. What happened
 * before the app replaced the static page was noted by the first script (visitorInput.ts) and
 * is where this starts on a first load. A navigation (a click on a link, which is itself
 * input) starts over, so the click that asked for a section does not cancel the move to it.
 */
export function useScrollInput(): RefObject<boolean> {
  const { key } = useLocation()
  const [before] = useState(scrolledBeforeApp)
  const input = useRef(before)
  const seen = useRef(key)
  // The first render can yield before it commits (it is a transition), and the visitor can scroll in that gap: the first script
  // has noted it by the time this runs, at the commit, before KeepScroll (rendered after the page) forgets the note.
  useLayoutEffect(() => {
    if (scrolledBeforeApp()) input.current = true
  }, [])
  useEffect(() => {
    // Only a navigation resets it (not the first run, and not the second one a development double render makes).
    if (seen.current === key) return
    seen.current = key
    input.current = false
  }, [key])
  useEffect(() => {
    const note = () => {
      input.current = true
    }
    for (const event of INPUT_EVENTS) window.addEventListener(event, note, { passive: true })
    return () => {
      for (const event of INPUT_EVENTS) window.removeEventListener(event, note)
    }
  }, [])
  return input
}

/**
 * Where a navigation meant the page to be, for content that arrives after the router has
 * scrolled: the sections after the hero come in a chunk of their own, and grow again as
 * the demo's scenarios, fonts and pictures load. The router scrolled once, when the content
 * was not there yet (a cold load of /#faq, a reload or Back to a saved position), so this
 * applies the router's decision again once the content exists (the saved position on
 * history navigation, otherwise the fragment's section below its scroll margin), and keeps
 * it while the layout above settles. It lets go as soon as the visitor scrolls, the layout
 * has been still for SETTLE_QUIET_MS, or after SETTLE_LIMIT_MS.
 *
 * When the content first appears the position is applied at once, as a browser jumps to a
 * fragment on load. On a later navigation (a link within the page) the router has already
 * scrolled, with the page's smooth scrolling, so this only keeps the target in place if the
 * layout changes, and follows the page's scroll behaviour while it does. If the visitor
 * scrolled before the content arrived (`scrolledByVisitor`, from useScrollInput), their
 * position is theirs and nothing is applied.
 */
export function useSettledScroll(root: RefObject<HTMLElement | null>, scrolledByVisitor?: RefObject<boolean>) {
  const { hash, key } = useLocation()
  const restored = useRestoredScroll()
  const arrived = useRef(false)
  useEffect(() => {
    const first = !arrived.current
    arrived.current = true
    if (first && scrolledByVisitor?.current) return
    const id = fragmentId(hash)
    const target = (): number | null => {
      if (restored !== null) return restored
      if (id === null) return null
      const element = document.getElementById(id)
      if (!element || !root.current?.contains(element)) return null
      const margin = parseFloat(getComputedStyle(element).scrollMarginTop) || 0
      return element.getBoundingClientRect().top + window.scrollY - margin
    }
    if (target() === null) return

    let done = false
    const hold = () => {
      const top = target()
      if (top !== null && Math.abs(window.scrollY - top) > 1) window.scrollTo(first ? { top, behavior: 'instant' } : { top })
    }
    if (first) hold()

    let quiet = window.setTimeout(stop, SETTLE_QUIET_MS)
    const limit = window.setTimeout(stop, SETTLE_LIMIT_MS)
    const observer =
      typeof ResizeObserver === 'undefined'
        ? null
        : new ResizeObserver(() => {
            if (done) return
            hold()
            window.clearTimeout(quiet)
            quiet = window.setTimeout(stop, SETTLE_QUIET_MS)
          })
    observer?.observe(document.body)
    if (root.current) for (const child of root.current.children) observer?.observe(child)
    for (const event of INPUT_EVENTS) window.addEventListener(event, stop, { passive: true, once: true })

    function stop() {
      done = true
      observer?.disconnect()
      window.clearTimeout(quiet)
      window.clearTimeout(limit)
      for (const event of INPUT_EVENTS) window.removeEventListener(event, stop)
    }
    return stop
    // key: a new navigation to the same fragment (a second click on the same link) holds again.
  }, [hash, key, restored, root, scrolledByVisitor])
}
