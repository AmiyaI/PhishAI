import { useContext, useLayoutEffect } from 'react'
import { UNSAFE_DataRouterStateContext } from 'react-router'
import { releaseFirstLoad } from './hydration.ts'

/**
 * Ends the first load's instant scrolling once the router has restored the position it was given (src/main.tsx). Rendered right
 * after <ScrollRestoration />, whose layout effect does the scrolling: effects of siblings run in order, so this runs after it,
 * and the restoration is made while scrolling is still instant, never as a glide that a moment later would be seen.
 */
export function FirstLoadEnd() {
  const restored = useContext(UNSAFE_DataRouterStateContext)?.restoreScrollPosition
  useLayoutEffect(() => {
    if (typeof restored === 'number') releaseFirstLoad()
  }, [restored])
  return null
}
