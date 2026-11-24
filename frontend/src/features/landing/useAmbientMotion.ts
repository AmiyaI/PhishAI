import { useCallback, useEffect, useState, type RefObject } from 'react'

/** Remembers a visitor's choice to stop the hero's background motion. */
export const AMBIENT_STORAGE_KEY = 'phishai-ambient'
const REDUCED_MOTION = '(prefers-reduced-motion: reduce)'
/** Below this share of the stage on screen, nobody is watching the motion. */
const VISIBLE_SHARE = 0.1

function readStoredPause(): boolean {
  try {
    return window.localStorage.getItem(AMBIENT_STORAGE_KEY) === 'paused'
  } catch {
    // Storage can be blocked; the motion simply runs until paused again.
    return false
  }
}

function storePause(paused: boolean): void {
  try {
    if (paused) window.localStorage.setItem(AMBIENT_STORAGE_KEY, 'paused')
    else window.localStorage.removeItem(AMBIENT_STORAGE_KEY)
  } catch {
    // The choice still applies for this visit.
  }
}

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(REDUCED_MOTION).matches
}

export type AmbientMotion = {
  /** Whether the loops run right now: not paused, on screen, tab visible, motion allowed. */
  running: boolean
  /** The visitor's own choice, which the pause control shows and toggles. */
  userPaused: boolean
  /** Under reduced motion nothing loops, so there is nothing to pause. */
  reducedMotion: boolean
  toggle: () => void
}

/**
 * The state of a luminous moment's looping decoration (design rules B7,
 * ambient loops). It runs only while at least 10% of the stage is on screen
 * and the tab is visible, never under reduced motion, and a visible control
 * stops it for good (WCAG 2.2.2): the choice is remembered across visits.
 */
export function useAmbientMotion(stage: RefObject<HTMLElement | null>): AmbientMotion {
  const [userPaused, setUserPaused] = useState(readStoredPause)
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion)
  const [onScreen, setOnScreen] = useState(true)
  const [tabVisible, setTabVisible] = useState(() => document.visibilityState !== 'hidden')

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(REDUCED_MOTION)
    const onChange = (event: MediaQueryListEvent) => {
      setReducedMotion(event.matches)
    }
    query.addEventListener('change', onChange)
    return () => {
      query.removeEventListener('change', onChange)
    }
  }, [])

  useEffect(() => {
    const element = stage.current
    if (!element || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[entries.length - 1]
        if (entry) setOnScreen(entry.isIntersecting && entry.intersectionRatio >= VISIBLE_SHARE)
      },
      { threshold: [0, VISIBLE_SHARE, 0.5, 1] },
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [stage])

  useEffect(() => {
    const onVisibility = () => {
      setTabVisible(document.visibilityState !== 'hidden')
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  const toggle = useCallback(() => {
    setUserPaused((paused) => {
      storePause(!paused)
      return !paused
    })
  }, [])

  return { running: !userPaused && !reducedMotion && onScreen && tabVisible, userPaused, reducedMotion, toggle }
}
