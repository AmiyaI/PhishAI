import { useLayoutEffect, type RefObject } from 'react'

/** On the page's root while a round bar is shown: styles/index.css draws the band and clears focused controls of the chrome. */
export const ROUND_CHROME_ATTRIBUTE = 'data-round-chrome'
/** Where the round's chrome (the floating site header and the sticky round bar) ends, from the top of the viewport. */
export const CHROME_BOTTOM = '--chrome-bottom'

/**
 * While a round bar is shown, the page knows where the chrome above its content ends: the bar's
 * own sticky offset plus its height, measured, never assumed, and measured again whenever the bar
 * changes size (a wrapped label, a zoomed page). styles/index.css uses it twice: the frosted band
 * behind the site header and the bar runs exactly that far, so no scrolled content shows between
 * or around them, and the page's scroll padding clears it, so a control that takes focus is never
 * hidden under them (WCAG 2.4.11).
 */
export function useRoundChrome(bar: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const element = bar.current
    if (!element) return
    const page = document.documentElement
    const measure = () => {
      const top = Number.parseFloat(getComputedStyle(element).top)
      page.style.setProperty(CHROME_BOTTOM, `${String(Math.ceil((Number.isFinite(top) ? top : 0) + element.offsetHeight))}px`)
    }
    measure()
    page.setAttribute(ROUND_CHROME_ATTRIBUTE, '')
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null
    observer?.observe(element)
    window.addEventListener('resize', measure)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', measure)
      page.removeAttribute(ROUND_CHROME_ATTRIBUTE)
      page.style.removeProperty(CHROME_BOTTOM)
    }
  }, [bar])
}
