// The "why this matters" stage's behaviour: which layout it takes, which fact
// is on stage, and how a figure counts up as it arrives. The rules themselves
// are pure and tested in stakeBeats.ts; these hooks only read the page.
import { useEffect, useState, type RefObject } from 'react'
import { beatForProgress, cardForScroll, figureAt, parseFigure, pinnedProgress } from './stakeBeats.ts'

/**
 * How the five facts are laid out. `pinned`: the stage holds while the
 * reader scrolls through them, one at a time (tablets and up, where the
 * browser has scroll timelines). `swipe`: a row of cards (phones). `static`:
 * every fact at once, in a compact grid (the visitor paused the animations,
 * prefers reduced motion, or the browser has no scroll timelines).
 */
export type StakesLayout = 'pinned' | 'swipe' | 'static'

/** Wide and tall enough to hold one fact on a pinned screen beside the heading. */
export const PIN_QUERY = '(min-width: 48rem) and (min-height: 32rem)'

function matches(query: string): boolean {
  return typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : true
}

function hasScrollTimelines(): boolean {
  return typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('animation-timeline: view()')
}

export function useStakesLayout(still: boolean): StakesLayout {
  const [wide, setWide] = useState(() => matches(PIN_QUERY))
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(PIN_QUERY)
    const onChange = () => {
      setWide(query.matches)
    }
    query.addEventListener('change', onChange)
    return () => {
      query.removeEventListener('change', onChange)
    }
  }, [])
  if (still) return 'static'
  if (!wide) return 'swipe'
  return hasScrollTimelines() ? 'pinned' : 'static'
}

/**
 * While pinned, the fact on stage for the reader's position in the track:
 * one passive scroll listener, at most one measurement per frame (B7). The
 * pinned distance is the track's height less the stage's own.
 */
export function usePinnedBeat(track: RefObject<HTMLElement | null>, stage: RefObject<HTMLElement | null>, count: number, enabled: boolean): number {
  const [active, setActive] = useState(0)
  useEffect(() => {
    const element = track.current
    if (!enabled || !element) return
    let frame = 0
    const measure = () => {
      frame = 0
      const rect = element.getBoundingClientRect()
      const height = stage.current?.offsetHeight ?? window.innerHeight
      setActive(beatForProgress(pinnedProgress(rect.top, rect.height, height), count))
    }
    const onScroll = () => {
      if (frame === 0) frame = window.requestAnimationFrame(measure)
    }
    frame = window.requestAnimationFrame(measure)
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      if (frame !== 0) window.cancelAnimationFrame(frame)
    }
  }, [track, stage, count, enabled])
  return enabled ? active : 0
}

/** On a phone, the card in view in the row, from its scroll position, one measurement per frame. */
export function useSwipeCard(row: RefObject<HTMLElement | null>, count: number, enabled: boolean): number {
  const [active, setActive] = useState(0)
  useEffect(() => {
    const element = row.current
    if (!enabled || !element) return
    let frame = 0
    const measure = () => {
      frame = 0
      const [first, second] = [...element.children] as HTMLElement[]
      const stride = first && second ? second.offsetLeft - first.offsetLeft : element.clientWidth
      setActive(cardForScroll(element.scrollLeft, stride, count))
    }
    const onScroll = () => {
      if (frame === 0) frame = window.requestAnimationFrame(measure)
    }
    frame = window.requestAnimationFrame(measure)
    element.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      element.removeEventListener('scroll', onScroll)
      if (frame !== 0) window.cancelAnimationFrame(frame)
    }
  }, [row, count, enabled])
  return enabled ? active : 0
}

/** How long a figure takes to count up to its value as it arrives. */
export const COUNT_MS = 1100

/**
 * The figure as it reads right now: counting up from zero over COUNT_MS the
 * first time `run` turns true, then the figure itself for good. A figure that
 * is only words ("Every week") never counts. Callers pass `run` false while
 * the section is still, so nothing counts when the visitor paused or prefers
 * reduced motion.
 */
export function useCountUp(figure: string, run: boolean): string {
  const [shown, setShown] = useState(figure)
  const [done, setDone] = useState(false)
  useEffect(() => {
    if (!run || done || !parseFigure(figure)) return
    let frame = 0
    const start = performance.now()
    const tick = (now: number) => {
      const elapsed = now - start
      setShown(figureAt(figure, elapsed, COUNT_MS))
      if (elapsed < COUNT_MS) frame = window.requestAnimationFrame(tick)
      else setDone(true)
    }
    frame = window.requestAnimationFrame(tick)
    return () => {
      window.cancelAnimationFrame(frame)
      setShown(figure)
    }
  }, [figure, run, done])
  return shown
}
