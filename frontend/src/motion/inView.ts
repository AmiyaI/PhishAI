// Watching an element come into view, with margins measured in shares of the
// window's height. IntersectionObserver resolves a percentage rootMargin
// against the root's width, even for the top and bottom margins, so "-25%"
// on a wide, short window reaches far past the screen's height and an
// element in plain view never counts as seen. These margins are pixels,
// worked out from the window's height and worked out again when it resizes.
import { useEffect, useState, useSyncExternalStore, type RefObject } from 'react'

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

export function useSeenOnce(element: RefObject<Element | null>, margin: ViewMargin, skip = false): boolean {
  // Read through useSyncExternalStore so the prerendered page (scripts/prerender.ts) and the first
  // hydrating render both say "not seen"; the stylesheet shows the content without scripts.
  const unobservable = useSyncExternalStore(
    subscribeNever,
    () => typeof IntersectionObserver === 'undefined',
    () => false,
  )
  const [watched, setSeen] = useState(false)
  const seen = watched || unobservable
  const { top, bottom } = margin
  useEffect(() => {
    const target = element.current
    if (seen || skip || !target) return
    const stop = observeInView(target, { top, bottom }, (entry) => {
      if (entry.isIntersecting) setSeen(true)
    })
    return stop
  }, [element, seen, skip, top, bottom])
  return seen
}
