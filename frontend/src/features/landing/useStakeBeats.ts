// The "why this matters" stage's behaviour: which layout it takes, whether the
// pinned stage fits the screen, and which fact is on stage. The rules
// themselves are pure and tested in stakeBeats.ts; these hooks only read the
// page.
import { useCallback, useEffect, useLayoutEffect, useState, type RefObject } from 'react'
import { useClientState } from '../../site/hydration.ts'
import { beatForProgress, cardForScroll, pinFits, pinnedProgress } from './stakeBeats.ts'

/**
 * How the five facts are laid out. `pinned`: the stage holds while the
 * reader scrolls through them, one at a time (tablets and up, where the
 * browser has scroll timelines and the stage fits the screen). `swipe`: a row
 * of cards (phones). `static`: every fact at once, in a compact grid (the
 * visitor paused the animations, prefers reduced motion, the browser has no
 * scroll timelines, or the screen is too short to hold the stage). `initial`:
 * the build's page and the app's first render, before the visitor's own
 * values may be read: the markup of every layout at once, and the stylesheet
 * shows the layout public/theme-init.js decided for this browser
 * (data-stakes), so the document has the same size before and after the app
 * starts.
 */
export type StakesLayout = 'pinned' | 'swipe' | 'static' | 'initial'

/** Wide enough to hold one fact on a pinned stage; whether it is tall enough is measured (usePinnedStage). */
export const PIN_QUERY = '(min-width: 48rem)'

function matches(query: string): boolean {
  return typeof window.matchMedia === 'function' ? window.matchMedia(query).matches : true
}

function hasScrollTimelines(): boolean {
  return typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('animation-timeline: view()')
}

/** A pinned stage that did not fit: the window width it was measured at, and the height it needs. */
type TooTall = { width: number; needed: number }

/**
 * The layout, and the report a pinned stage makes when it does not fit the
 * screen. A stage too tall for the screen gives way to the static layout
 * until the window is tall enough for it, or changes width (which rewraps
 * the stage, so it is measured again).
 */
export function useStakesLayout(still: boolean): [StakesLayout, (tooTall: TooTall) => void] {
  // The prerendered page carries the markup of every layout and the stylesheet picks one (see StakesLayout); the app's own is chosen right after hydration.
  const [wide, setWide, ready] = useClientState(() => matches(PIN_QUERY), false)
  const [tooTall, setTooTall] = useState<TooTall | null>(null)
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
  }, [setWide])
  useEffect(() => {
    if (!tooTall) return
    const onResize = () => {
      if (window.innerWidth !== tooTall.width || window.innerHeight >= tooTall.needed) setTooTall(null)
    }
    window.addEventListener('resize', onResize, { passive: true })
    return () => {
      window.removeEventListener('resize', onResize)
    }
  }, [tooTall])
  const report = useCallback((next: TooTall) => {
    setTooTall(next)
  }, [])
  if (!ready) return ['initial', report]
  if (still) return ['static', report]
  if (!wide) return ['swipe', report]
  return [hasScrollTimelines() && !tooTall ? 'pinned' : 'static', report]
}

/** Where a pinned stage holds, in pixels from the top of the screen (its resolved sticky top). */
function stickyTopOf(stage: HTMLElement): number {
  return Number.parseFloat(getComputedStyle(stage).top) || 0
}

/**
 * While pinned, sizes the track to the stage: the stage is as tall as its
 * content (not a whole screen, so nothing empty scrolls by when it lets go),
 * held centred on the screen, and the track is that height plus a share of
 * scroll per fact (sections.css reads --pin-h). Measured before paint and
 * whenever the stage or the window changes size; a stage that does not fit
 * under the header is reported, and the facts go static.
 */
export function usePinnedStage(track: RefObject<HTMLElement | null>, stage: RefObject<HTMLElement | null>, enabled: boolean, onTooTall: (tooTall: TooTall) => void): void {
  useLayoutEffect(() => {
    const trackElement = track.current
    const stageElement = stage.current
    if (!enabled || !trackElement || !stageElement) return
    let frame = 0
    const measure = () => {
      frame = 0
      const height = stageElement.offsetHeight
      trackElement.style.setProperty('--pin-h', `${String(height)}px`)
      const top = stickyTopOf(stageElement)
      if (!pinFits(height, window.innerHeight, top)) onTooTall({ width: window.innerWidth, needed: height + 2 * top })
    }
    const schedule = () => {
      if (frame === 0) frame = window.requestAnimationFrame(measure)
    }
    measure()
    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(schedule)
    resize?.observe(stageElement)
    window.addEventListener('resize', schedule, { passive: true })
    return () => {
      resize?.disconnect()
      window.removeEventListener('resize', schedule)
      if (frame !== 0) window.cancelAnimationFrame(frame)
      trackElement.style.removeProperty('--pin-h')
    }
  }, [track, stage, enabled, onTooTall])
}

/**
 * While pinned, the fact on stage for the reader's position in the track:
 * one passive scroll listener, at most one measurement per frame (B7). The
 * pinned distance is the track's height less the stage's own, from where the
 * stage holds.
 */
export function usePinnedBeat(track: RefObject<HTMLElement | null>, stage: RefObject<HTMLElement | null>, count: number, enabled: boolean): number {
  const [active, setActive] = useState(0)
  useEffect(() => {
    const element = track.current
    const stageElement = stage.current
    if (!enabled || !element || !stageElement) return
    let frame = 0
    const measure = () => {
      frame = 0
      const rect = element.getBoundingClientRect()
      setActive(beatForProgress(pinnedProgress(rect.top, rect.height, stageElement.offsetHeight, stickyTopOf(stageElement)), count))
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
