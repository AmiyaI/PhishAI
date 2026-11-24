import { useEffect, useState, type RefObject } from 'react'
import { useMotion, type SectionMotion } from './motionStore.ts'

/** Below this share of the watched element on screen, nobody is watching its motion. */
const VISIBLE_SHARE = 0.1

/**
 * The motion state of one section, which it writes to its own data-motion
 * attribute. Every animation inside follows it: the stylesheet pauses or
 * removes the section's CSS animations from that attribute, and scripted
 * animations (useAnimationsFollow) pause, play or cancel with it. So the
 * entrance, the loops and anything driven by the scroll all stop together:
 * when the visitor pauses, when reduced motion is on, when the section is
 * off screen and when the tab is hidden.
 */
export function useSectionMotion(watched: RefObject<HTMLElement | null>): SectionMotion {
  const { still } = useMotion()
  const [onScreen, setOnScreen] = useState(true)
  const [tabVisible, setTabVisible] = useState(() => document.visibilityState !== 'hidden')

  useEffect(() => {
    const element = watched.current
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
  }, [watched])

  useEffect(() => {
    const onVisibility = () => {
      setTabVisible(document.visibilityState !== 'hidden')
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])

  if (still) return 'still'
  return onScreen && tabVisible ? 'running' : 'paused'
}
