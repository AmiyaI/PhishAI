// Watching an element come into view, with margins measured in shares of the
// window's height. IntersectionObserver resolves a percentage rootMargin
// against the root's width, even for the top and bottom margins, so "-25%"
// on a wide, short window reaches far past the screen's height and an
// element in plain view never counts as seen. These margins are pixels,
// worked out from the window's height and worked out again when it resizes.
import { useEffect, useRef, useState, useSyncExternalStore, type RefObject } from 'react'
import { renderingPrerenderedContent } from '../site/hydration.ts'

/** How far the watched area reaches past the top and bottom of the window, as shares of its height: negative pulls the edge in, positive pushes it out. */
export type ViewMargin = { top?: number | undefined; bottom?: number | undefined }

/** The rootMargin for a window `height` pixels tall, in whole pixels. */
export function viewMargin(margin: ViewMargin, height: number): string {
  const px = (share = 0) => `${String(Math.round(share * height))}px`
  return `${px(margin.top)} 0px ${px(margin.bottom)} 0px`
}

/**
 * Calls `onChange` with each intersection of `element` against the window
 * shrunk or grown by `margin`, observing again with fresh pixels whenever the
 * window resizes. Returns the function that stops watching.
 */
export function observeInView(element: Element, margin: ViewMargin, onChange: (entry: IntersectionObserverEntry) => void, threshold?: number | number[]): () => void {
  let observer: IntersectionObserver | null = null
  let height = -1
  const watch = () => {
    if (window.innerHeight === height) return
    height = window.innerHeight
    observer?.disconnect()
    observer = new IntersectionObserver((entries) => {
      for (const entry of entries) onChange(entry)
    }, { rootMargin: viewMargin(margin, height), ...(threshold === undefined ? {} : { threshold }) })
    observer.observe(element)
  }
  watch()
  window.addEventListener('resize', watch, { passive: true })
  return () => {
    window.removeEventListener('resize', watch)
    observer?.disconnect()
  }
}

/**
 * Whether `element` has come into view (within `margin`), once: it stays true
 * after. True from the start where IntersectionObserver is missing, so
 * nothing waits on it, and while `skip` is true (the element shows its final
 * state anyway).
 */
const subscribeNever = () => () => undefined

/**
 * Whether `element` has come into view (within `margin`), once: it stays true after.
 *
 * A prerendered page is visible by default: its elements start as seen (the build's render says
 * so, and so does the hydrating render), and the app hides only those that are below the screen
 * when it first looks, to reveal them as they come near. So content is never hidden by anything
 * but this controller having run: with the app's code slow or failing, the page stays readable.
 * Elsewhere (a render that is not a hydration) it starts unseen, as it always did.
 */
export function useSeenOnce(element: RefObject<Element | null>, margin: ViewMargin, skip = false): boolean {
  const unobservable = useSyncExternalStore(
    subscribeNever,
    () => typeof IntersectionObserver === 'undefined',
    () => false,
  )
  const [prerendered] = useState(renderingPrerenderedContent)
  const [watched, setSeen] = useState(prerendered)
  // False until the first look has decided whether a prerendered element is hidden.
  const judged = useRef(!prerendered)
  const seen = watched || unobservable
  const { top, bottom } = margin
  useEffect(() => {
    const target = element.current
    if (seen && judged.current) return
    // Nothing to watch with: everything stays shown.
    if (typeof IntersectionObserver === 'undefined') {
      judged.current = true
      return
    }
    if (skip || !target) return
    return observeInView(target, { top, bottom }, (entry) => {
      if (entry.isIntersecting) {
        judged.current = true
        setSeen(true)
      } else if (!judged.current) {
        judged.current = true
        // Only an element wholly below the screen waits for its turn. The observer's margin pulls its edge in
        // and leaves out what is above, so "not intersecting" alone would hide what is on screen near the fold.
        if (entry.boundingClientRect.top >= window.innerHeight) setSeen(false)
      }
    })
  }, [element, seen, skip, top, bottom])
  return seen
}
