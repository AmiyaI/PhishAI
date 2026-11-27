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

  // Whether this browser holds a sign in session, so the header shows the right account link from the first paint
  // (mirrors hasStoredSession in src/auth/storedSession.ts). A hint only: the app reads the real session.
  try {
    // The build puts the configured client's id here; the key is that client's, as in hasStoredSession (src/auth/storedSession.ts).
    var client = '__COGNITO_CLIENT_ID__'
    var wanted = client === '' ? null : client.indexOf('__') === 0 ? undefined : 'CognitoIdentityServiceProvider.' + client + '.LastAuthUser'
    var stored =
      wanted === null
        ? false
        : Object.keys(window.localStorage).some(function (key) {
            return wanted === undefined ? key.indexOf('CognitoIdentityServiceProvider.') === 0 && key.slice(-13) === '.LastAuthUser' : key === wanted
          })
    if (stored) document.documentElement.dataset.session = ''
  } catch {
    // Storage can be blocked; nothing is stored then.
  }

  // Whether the visitor has scrolled since the page loaded, and where to: one record, from the earliest moment,
  // for everything that moves the page once the app has started (src/site/visitorScroll.ts). A scroll counts
  // when the visitor's own input came just before it, so the browser's own jump to a fragment does not.
  var visitor = { scrolled: false, top: 0 }
  window.__phishaiVisitor = visitor
  var lastInput = 0
  ;['wheel', 'touchstart', 'pointerdown', 'keydown'].forEach(function (type) {
    window.addEventListener(type, function () { lastInput = Date.now() }, { passive: true, capture: true })
  })
  window.addEventListener(
    'scroll',
    function () {
      if (Date.now() - lastInput > 1500) return
      visitor.scrolled = true
      visitor.top = window.scrollY
    },
    { passive: true },
  )
})()
