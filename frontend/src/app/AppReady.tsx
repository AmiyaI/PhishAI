import { useEffect } from 'react'

/**
 * Marks the app ready (data-app-ready on the document). The static page the build wrote shows only what works without the
 * app: its controls (menu, theme, pause, demo, forms) are hidden by the stylesheet until this attribute is there
 * (src/styles/index.css). Readiness means one thing: the app's root has committed and its handlers are live. So it is set
 * here, by the first effect of a component rendered beside everything else at the root (src/main.tsx), and nowhere else:
 * every start passes through it (the public pages, the signed in app, an error or recovery screen, the configuration error).
 */
export function AppReady() {
  useEffect(() => {
    document.documentElement.dataset['appReady'] = ''
  }, [])
  return null
}
