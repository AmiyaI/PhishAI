import { useEffectEvent, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { handOffFocus, type FocusClaim } from './focusHandoff.ts'

/**
 * A screen that replaces what led to it hands focus to its heading (the returned `ref`) once
 * per `key`, for `claim`, the claim of the action that led to it (focusHandoff.ts). `said` is
 * what the screen's polite status region says: nothing when focus moved there (the heading is read out
 * itself), `announcement` when the handoff was declined, so the screen is heard once either way.
 * The claim is read when the handoff runs, so a newer claim passed in later never re-runs it.
 * Mark the target `data-focus-handoff`, so a route change's own watch for a late heading
 * (useRouteFocus) leaves it to this screen, and the screen is never announced twice.
 */
export function useFocusHandoff<T extends HTMLElement>(claim: FocusClaim, announcement: string, key: string): { ref: RefObject<T | null>; said: string } {
  const target = useRef<T>(null)
  const [declined, setDeclined] = useState<string | null>(null)
  const latestClaim = useEffectEvent(() => claim)
  // In the commit that shows the screen, so nothing (a screen reader, a test) sees focus left behind on what it replaced.
  useLayoutEffect(() => {
    const element = target.current
    setDeclined(document.activeElement === element || handOffFocus(element, latestClaim()) ? null : key)
  }, [key])
  return { ref: target, said: declined === key ? announcement : '' }
}
