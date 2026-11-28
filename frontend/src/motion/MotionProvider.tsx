import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useClientState } from '../site/clientState.ts'
import { MotionContext, REDUCED_MOTION_QUERY, prefersReducedMotion, readStoredPause, storePause } from './motionStore.ts'

/**
 * The one source of truth for whether the site animates (design rules B7).
 * The visitor's choice from the footer control is remembered across visits,
 * and the system's reduced motion setting stops everything as well. The root
 * element carries the result as data-motion, so stylesheet rules outside any
 * section (the loading skeleton) can follow it too. It also holds the one live
 * region that confirms a change the visitor made, whichever of the page's
 * controls (beside the skip link, in the footer) they used, so a change is
 * announced once.
 */
export function MotionProvider({ children }: { children: ReactNode }) {
  const [userPaused, setUserPaused] = useClientState(readStoredPause, false)
  const [reducedMotion, setReducedMotion] = useClientState(prefersReducedMotion, false)
  // Announce only a change the visitor made, not the state a page loads in.
  const [changed, setChanged] = useState(false)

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
  }, [setReducedMotion])

  const still = userPaused || reducedMotion

  useEffect(() => {
    document.documentElement.dataset['motion'] = still ? 'still' : 'auto'
  }, [still])

  const toggle = useCallback(() => {
    setUserPaused((paused) => {
      storePause(!paused)
      return !paused
    })
    setChanged(true)
  }, [setUserPaused])

  const value = useMemo(() => ({ still, userPaused, reducedMotion, toggle }), [still, userPaused, reducedMotion, toggle])
  return (
    <MotionContext value={value}>
      {children}
      <span className="sr-only" role="status" aria-live="polite">
        {changed ? (userPaused ? 'Animations paused.' : 'Animations playing.') : ''}
      </span>
    </MotionContext>
  )
}
