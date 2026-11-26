import { useLayoutEffect } from 'react'

/**
 * A round screen that replaces the one before it (the next message, the summary) starts at the
 * top of the page, before its first paint: the screen it replaced was often scrolled down to its
 * feedback, and the focus handoff alone scrolls only as far as the heading, which would leave it
 * under the site header and the round bar. Call it after the screen's focus handoff, once per
 * screen (`key`).
 */
export function useScreenTop(key: string): void {
  useLayoutEffect(() => {
    if (window.scrollY > 0) window.scrollTo({ top: 0, behavior: 'instant' })
  }, [key])
}
