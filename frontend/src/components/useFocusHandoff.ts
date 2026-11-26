import { useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { handOffFocus, type FocusClaim } from './focusHandoff.ts'

/**
 * A screen that replaces what led to it hands focus to its heading (the returned `ref`) once
 * per `key`, for `claim`, the claim of the action that led to it (focusHandoff.ts). `said` is
 * what the screen's polite status region says: nothing when focus moved there (the heading is read out
 * itself), `announcement` when the handoff was declined, so the screen is heard once either way.
 * `moved` says which happened, or null until the handoff has run (a screen with more to say
 * than its heading waits for it). The claim is read when the handoff runs, so a newer claim
 * passed in later never re-runs it.
 * Mark the target `data-focus-handoff`, so a route change's own watch for a late heading
 * (useRouteFocus) leaves it to this screen, and the screen is never announced twice.
 *
 * `toTop`: a screen that replaces one the learner had scrolled down (the next message, the round
 * summary) also starts at the top of the page, before its first paint, so its heading is not left
 * under the site header and the round bar. The page is the learner's as much as focus is, so it
 * scrolls by the same decision: only when the handoff gave the screen focus. A learner who moved
 * on meanwhile keeps both their focus and their place on the page.
 */
export function useFocusHandoff<T extends HTMLElement>(
  claim: FocusClaim,
  announcement: string,
  key: string,
  { toTop = false }: { toTop?: boolean } = {},
): { ref: RefObject<T | null>; said: string; moved: boolean | null } {
  const target = useRef<T>(null)
  const [outcome, setOutcome] = useState<{ key: string; moved: boolean } | null>(null)
  const latestClaim = useEffectEvent(() => claim)
  const scrollsToTop = useEffectEvent(() => toTop)
  // In the commit that shows the screen, so nothing (a screen reader, a test) sees focus left behind on what it replaced.
  useLayoutEffect(() => {
    const element = target.current
    const moved = document.activeElement === element || handOffFocus(element, latestClaim())
    if (moved && scrollsToTop() && window.scrollY > 0) window.scrollTo({ top: 0, behavior: 'instant' })
    setOutcome({ key, moved })
  }, [key])
  const settled = outcome?.key === key ? outcome : null
  return { ref: target, said: settled && !settled.moved ? announcement : '', moved: settled ? settled.moved : null }
}
