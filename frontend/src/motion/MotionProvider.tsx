import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { MotionContext, REDUCED_MOTION_QUERY, prefersReducedMotion, readStoredPause, storePause } from './motionStore.ts'

/**
 * The one source of truth for whether the site animates (design rules B7).
 * The visitor's choice from the footer control is remembered across visits,
 * and the system's reduced motion setting stops everything as well. The root
 * element carries the result as data-motion, so stylesheet rules outside any
 * section (the loading skeleton) can follow it too.
 */
export function MotionProvider({ children }: { children: ReactNode }) {
  const [userPaused, setUserPaused] = useState(readStoredPause)
  const [reducedMotion, setReducedMotion] = useState(prefersReducedMotion)

  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(REDUCED_MOTION_QUERY)
    const onChange = (event: MediaQueryListEvent) => {
      setReducedMotion(event.matches)
    }
    query.addEventListener('change', onChange)
    return () => {
      query.removeEventListener('change', onChange)
    }
  }, [])

  const still = userPaused || reducedMotion

  useEffect(() => {
    document.documentElement.dataset['motion'] = still ? 'still' : 'auto'
  }, [still])

  const toggle = useCallback(() => {
    setUserPaused((paused) => {
      storePause(!paused)
      return !paused
    })
  }, [])

  const value = useMemo(() => ({ still, userPaused, reducedMotion, toggle }), [still, userPaused, reducedMotion, toggle])
  return <MotionContext value={value}>{children}</MotionContext>
}
