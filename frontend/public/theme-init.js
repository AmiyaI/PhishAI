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

  // The first load of a page jumps to its address's fragment at once: the page's smooth scrolling (src/styles/index.css) would
  // have the browser still gliding when the app takes the page over, and a document mid glide cannot be told from a visitor who
  // stopped there. The app removes the attribute once it has taken over (endFirstLoad in src/site/hydration.ts); with scripts
  // off it is never set and the page keeps its smooth scrolling, as plain HTML.
  document.documentElement.dataset.firstLoad = ''

  // Mirrors MotionProvider (src/motion): still when paused from the footer or under reduced motion.
  var still = false
  try {
    still = window.localStorage.getItem('phishai-motion') === 'paused'
  } catch {
    // Storage can be blocked; the system setting still applies.
  }
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) still = true
  document.documentElement.dataset.motion = still ? 'still' : 'auto'

  // The layout the "why this matters" section takes in this browser (mirrors useStakesLayout in src/features/landing/useStakeBeats.ts, bar
  // the one thing only a measurement tells: a screen too short for the pinned stage). The build's page carries the markup of every layout,
  // and the stylesheet shows this one from the first paint, so the page is as tall before the app starts as after it. Without this
  // script (scripts off) the stylesheet shows every fact at once.
  var stakes = 'static'
  if (!still) {
    if (!window.matchMedia('(min-width: 48rem)').matches) stakes = 'swipe'
    else if (typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('animation-timeline: view()')) stakes = 'pinned'
  }
  document.documentElement.dataset.stakes = stakes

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
})()
