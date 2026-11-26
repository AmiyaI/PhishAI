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
 */
export function useFocusHandoff<T extends HTMLElement>(
  claim: FocusClaim,
  announcement: string,
  key: string,
): { ref: RefObject<T | null>; said: string; moved: boolean | null } {
  const target = useRef<T>(null)
  const [outcome, setOutcome] = useState<{ key: string; moved: boolean } | null>(null)
  const latestClaim = useEffectEvent(() => claim)
  // In the commit that shows the screen, so nothing (a screen reader, a test) sees focus left behind on what it replaced.
  useLayoutEffect(() => {
    const element = target.current
    setOutcome({ key, moved: document.activeElement === element || handOffFocus(element, latestClaim()) })
  }, [key])
  const settled = outcome?.key === key ? outcome : null
  return { ref: target, said: settled && !settled.moved ? announcement : '', moved: settled ? settled.moved : null }
}
