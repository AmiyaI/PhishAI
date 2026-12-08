// Applies the saved or system theme before first paint, so the page never
// flashes the wrong theme, the visitor's saved pause of the animations
// (or the reduced motion setting), so nothing starts moving and then stops, and a hint of whether
// the visitor is signed in, so the static page's header shows the right account link. It runs as a classic blocking script from <head>,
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
  // Scripts run: the static page can say what is loading, and does not promise what scripts off never bring (src/styles/index.css).
  document.documentElement.dataset.js = ''
  document.documentElement.style.colorScheme = theme

  // Mirrors MotionProvider (src/motion): still when paused from the footer or under reduced motion. It is set once; the app
  // (which replaces the static page) keeps it true from then on.
  var pausedByVisitor = false
  try {
    pausedByVisitor = window.localStorage.getItem('phishai-motion') === 'paused'
  } catch {
    // Storage can be blocked; the system setting still applies.
  }
  var still = pausedByVisitor || window.matchMedia('(prefers-reduced-motion: reduce)').matches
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

  // Whether the visitor has scrolled the static page themselves before the app took over: the app keeps their place and does not
  // take them to the address's section (src/site/visitorInput.ts, src/features/landing/settledScroll.ts). It is noted here, in the
  // first script, because the app's own listeners do not exist yet while the static page is being read. It notes nothing once the
  // app is ready (data-app-ready), and its listeners are removed at the first input; the events are those of INPUT_EVENTS in settledScroll.ts.
  var inputEvents = ['wheel', 'touchstart', 'pointerdown', 'keydown']
  function noteInput() {
    stopNoting()
    if (!document.documentElement.hasAttribute('data-app-ready')) document.documentElement.dataset.visitorInput = ''
  }
  function stopNoting() {
    inputEvents.forEach(function (name) {
      window.removeEventListener(name, noteInput, true)
    })
  }
  inputEvents.forEach(function (name) {
    window.addEventListener(name, noteInput, { capture: true, passive: true })
  })
})()
