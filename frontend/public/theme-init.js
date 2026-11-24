// Applies the saved or system theme before first paint, so the page never
// flashes the wrong theme, and the visitor's saved pause of the animations
// (or the reduced motion setting), so nothing starts moving and then stops. It runs as a classic blocking script from <head>,
// before the app bundle loads, and mirrors resolveInitialTheme in
// src/theme/themeStore.ts (the storage key and the rule: a stored choice wins,
// then a light system preference, otherwise dark). It is a separate file
// because the Content-Security-Policy allows no inline script.
;(function () {
  var theme = null
  try {
    theme = window.localStorage.getItem('phishai-theme')
  } catch {
    // Storage can be blocked; the system preference still applies.
  }
  if (theme !== 'light' && theme !== 'dark') {
    theme = window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
  }
  document.documentElement.dataset.theme = theme
  document.documentElement.style.colorScheme = theme

  // Mirrors MotionProvider (src/motion): still when paused from the footer or under reduced motion.
  var still = false
  try {
    still = window.localStorage.getItem('phishai-motion') === 'paused'
  } catch {
    // Storage can be blocked; the system setting still applies.
  }
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) still = true
  document.documentElement.dataset.motion = still ? 'still' : 'auto'
})()
