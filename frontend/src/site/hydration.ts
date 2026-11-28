import { useCallback, useEffect, useState, useSyncExternalStore, type Dispatch, type SetStateAction } from 'react'

/*
 * The public pages are prerendered at build time (scripts/prerender.ts) and the app hydrates
 * them (src/main.tsx). Hydration needs the first render in the browser to produce exactly the
 * HTML the build wrote, so anything the build cannot know (the visitor's saved theme, motion
 * choice, stored session) starts from the build's default on that render and is read right
 * after. A render that is not a hydration (a client side navigation, the signed in app) reads
 * the real value at once, as before.
 */

let hydrating = false
let takenOver: { key: string; settle: boolean } | null = null

/** True while the page's first render in a browser is hydrating prerendered HTML, and always in the build's render. */
export function renderingPrerenderedContent(): boolean {
  return typeof window === 'undefined' || hydrating
}

/**
 * Opens the hydration window, which stays open until hydration has finished (the last section
 * of the page, or the layout of any other page, calls endHydration) or the visitor navigates.
 * It is tied to what hydration does, never to a clock: a slow connection must not change what
 * the first render produces. The same window covers rendering from scratch over a static page
 * (src/main.tsx), whose content is visible and must stay so until the replacement has the same.
 */
export function startHydration(): void {
  hydrating = true
}

export function endHydration(): void {
  hydrating = false
}

/**
 * The app takes over a prerendered page without scrolling it: the browser has already put the document
 * where the address (a fragment included) or the visitor's own scrolling left it, on real content. Whether
 * that position is the fragment's own (or not scrolled yet) is decided once at startup
 * (fragmentIsWhereTheDocumentIs, startup.ts) and remembered here with the address's location key: where it
 * is, the controller that settles a fragment into the lazily loaded sections holds that section in place;
 * anywhere else the visitor's position was handed to the router to restore (keepScrollPosition) and the
 * controller does not act for this address. Every later navigation is the app's own and scrolls as the app always did.
 */
export function markTakenOver(key: string, settle: boolean): void {
  takenOver = { key, settle }
}

export function clearTakenOver(): void {
  takenOver = null
}

/** Whether the address the app took over is one whose fragment it keeps in place (see fragmentIsWhereTheDocumentIs in startup.ts). */
export function takenOverSettles(key: string): boolean | null {
  return takenOver?.key === key ? takenOver.settle : null
}

/**
 * Lets the page's smooth scrolling apply again (public/theme-init.js turns it off for the first load, so the browser's own jump
 * to the address's fragment is instant and the document is already where the app compares it with). Called once the app has
 * taken over, and at the first navigation, which is the app's own and scrolls as it always did.
 */
/** The app is interactive: what the page held back until now (the footer's pause control) is offered, and the bootstrap stops following the viewport. */
export function markAppReady(): void {
  document.documentElement.dataset['appReady'] = ''
}

let firstLoadHeld = false

export function endFirstLoad(): void {
  if (!firstLoadHeld) delete document.documentElement.dataset['firstLoad']
}

/** Keeps the first load's instant scrolling past endFirstLoad, until releaseFirstLoad (the router's position restoration is still to come). */
export function holdFirstLoad(): void {
  firstLoadHeld = true
}

export function releaseFirstLoad(): void {
  firstLoadHeld = false
  endFirstLoad()
}

/** Ends the hydration window when the tree around it has hydrated (its effect runs after everything inside it). */
export function useEndHydration(): void {
  useEffect(() => {
    endHydration()
    markAppReady()
    // After the frame in which the router restored the position it was given, which must not glide.
    const frame = requestAnimationFrame(endFirstLoad)
    return () => {
      cancelAnimationFrame(frame)
    }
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
