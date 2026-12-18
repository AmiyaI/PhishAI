import { createContext, use } from 'react'

/** Remembers a visitor's choice to stop the page's animations. */
export const MOTION_STORAGE_KEY = 'phishai-motion'
export const REDUCED_MOTION_QUERY = '(prefers-reduced-motion: reduce)'

export function readStoredPause(): boolean {
  try {
    return window.localStorage.getItem(MOTION_STORAGE_KEY) === 'paused'
  } catch {
    // Storage can be blocked; the animations simply run until paused again.
    return false
  }
}

export function storePause(paused: boolean): void {
  try {
    if (paused) window.localStorage.setItem(MOTION_STORAGE_KEY, 'paused')
    else window.localStorage.removeItem(MOTION_STORAGE_KEY)
  } catch {
    // The choice still applies for this visit.
  }
}

export function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(REDUCED_MOTION_QUERY).matches
}

export type Motion = {
  /** Nothing animates: the visitor paused the animations, or prefers reduced motion. */
  still: boolean
  /** The visitor's own choice, made with the footer control. */
  userPaused: boolean
  /** The system setting; the footer control is not offered under it, as nothing moves. */
  reducedMotion: boolean
  toggle: () => void
}

export const MotionContext = createContext<Motion | null>(null)

export function useMotion(): Motion {
  const motion = use(MotionContext)
  if (!motion) throw new Error('useMotion must be used inside MotionProvider.')
  return motion
}

/**
 * What a section's animations do right now. `still`: none run at all, and
 * every element shows its final state (the visitor paused, or prefers reduced
 * motion). `paused`: they hold where they are (off screen or a hidden tab).
 * `running`: they play.
 */
export type SectionMotion = 'running' | 'paused' | 'still'
