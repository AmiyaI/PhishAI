import { useEffect } from 'react'
import { markAppReady } from '../site/hydration.ts'

/**
 * Marks the app ready (data-app-ready on the document: what the page held back until now, the pause controls, is offered, and the
 * bootstrap stops following the viewport). Readiness means one thing: the app's root has committed and its handlers are live. So
 * it is set here, by the first effect of a component rendered beside everything else at the root (src/main.tsx), and nowhere else:
 * every start passes through it (hydration, rendering from scratch, the signed in app, an error or recovery screen, the
 * configuration error), whatever lazy section is or is not there yet.
 */
export function AppReady() {
  useEffect(() => {
    markAppReady()
  }, [])
  return null
}
