import { useCallback, useEffect, useState, useSyncExternalStore, type Dispatch, type SetStateAction } from 'react'

/*
 * The public pages are prerendered at build time (scripts/prerender.ts) and the app hydrates
 * them (src/main.tsx). Hydration needs the first render in the browser to produce exactly the
 * HTML the build wrote, so anything the build cannot know (the visitor's saved theme, motion
 * choice, stored session) starts from the build's default on that render and is read right
 * after. A render that is not a hydration (a client side navigation, the signed in app) reads
 * the real value at once, as before.
 */

/** How far from its fragment's element a page may rest and still be where the address put it (the anchors' scroll margin). */
const FRAGMENT_TOLERANCE = 150

let hydrating = false
let scrolledTo = 0
let scrolledSince = false
let stopTracking: (() => void) | null = null

/** True while the page's first render in a browser is hydrating prerendered HTML, and always in the build's render. */
export function renderingPrerenderedContent(): boolean {
  return typeof window === 'undefined' || hydrating
}

/** The element a fragment names, or null: a malformed fragment (`#%`) names nothing and is not an error. */
function fragmentElement(hash: string): HTMLElement | null {
  if (hash.length < 2) return null
  try {
    return document.getElementById(decodeURIComponent(hash.slice(1)))
  } catch {
    return null
  }
}

/**
 * Opens the hydration window, which stays open until hydration has finished (the last section
 * of the page, or the layout of any other page, calls endHydration) or the visitor navigates.
 * It is tied to what hydration does, never to a clock: a slow connection must not change what
 * the first render produces. A prerendered page is readable and scrollable before the app
 * starts, so where the visitor scrolls to meanwhile is kept (see preservedScroll).
 */
export function startHydration(): void {
  hydrating = true
  scrolledTo = window.scrollY
  // With a fragment in the address the browser has already scrolled to it; the visitor has scrolled since if they are somewhere else.
  const target = fragmentElement(window.location.hash)
  scrolledSince = target !== null && Math.abs(window.scrollY - (target.getBoundingClientRect().top + window.scrollY)) > FRAGMENT_TOLERANCE
  const onScroll = () => {
    scrolledTo = window.scrollY
    scrolledSince = true
  }
  window.addEventListener('scroll', onScroll, { passive: true })
  stopTracking = () => {
    window.removeEventListener('scroll', onScroll)
  }
}

export function endHydration(): void {
  hydrating = false
  stopTracking?.()
  stopTracking = null
}

/**
 * Where the visitor is on the static page before the app takes over, while that is still the page
 * they are on, and whether they scrolled since the page loaded (their own position, which wins
 * over the one an address with a fragment names).
 */
export function preservedScroll(): { top: number; moved: boolean } {
  return hydrating ? { top: scrolledTo, moved: scrolledSince } : { top: 0, moved: false }
}

/** Ends the hydration window when the tree around it has hydrated (its effect runs after everything inside it). */
export function useEndHydration(): void {
  useEffect(() => {
    endHydration()
  }, [])
}

const subscribeNever = () => () => undefined

/**
 * Whether the browser's own values may be read in this render: false in the build's render and
 * in the render that hydrates a prerendered page (React renders the build's snapshot first, then
 * at once re-renders with the client's), true in every other client render.
 */
export function useBrowserReady(): boolean {
  return useSyncExternalStore(
    subscribeNever,
    () => true,
    () => false,
  )
}

/**
 * State that starts from the browser (storage, a media query). Until the browser may be read
 * (`ready`, see useBrowserReady) it is `serverValue`, the value the build rendered; after that
 * it is what `read` returns, until the setter is used.
 */
export function useClientState<T>(read: () => T, serverValue: T): [T, Dispatch<SetStateAction<T>>, boolean] {
  const ready = useBrowserReady()
  const [chosen, setChosen] = useState<{ value: T } | null>(null)
  const current = chosen ? chosen.value : ready ? read() : serverValue
  const set = useCallback<Dispatch<SetStateAction<T>>>(
    (action) => {
      setChosen((previous) => {
        const base = previous ? previous.value : ready ? read() : serverValue
        return { value: typeof action === 'function' ? (action as (value: T) => T)(base) : action }
      })
    },
    // `read` and `serverValue` are constants of the caller.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ready],
  )
  return [current, set, ready]
}
