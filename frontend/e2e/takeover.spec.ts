// How the app takes over the page the build prerendered (src/main.tsx, src/site/startup.ts): a
// chunk that cannot load, a slow one, route state a redirect left, a document served at another
// address, robots tags that follow the route, scrolling and the signed in header while the page is
// still static, the footer year and the theme control's name. Rules and reasons: docs/discoverability.md.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page, type Route } from '@playwright/test'
import { CHUNK_RELOAD_KEY } from '../src/app/chunkReload.ts'
import { mockApi, signIn } from './support.ts'

/** The site these tests run against, as vite build wrote it (playwright.config.ts). */
const BUILT_SITE = fileURLToPath(new URL('../.e2e/accounts/', import.meta.url))
const MAIN_BUNDLE = /\/assets\/index-[\w-]+\.js$/
const LANDING_CHUNK = /\/assets\/LandingPage-[\w-]+\.js$/

/** Collects what the browser logs as an error or warning, and uncaught errors. */
function problemsOf(page: Page): string[] {
  const problems: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error' || message.type() === 'warning') problems.push(message.text())
  })
  page.on('pageerror', (error) => problems.push(error.message))
  return problems
}

/** Holds the app's main script until `release` is called: the static page is all there is until then. */
async function holdMainBundle(page: Page): Promise<() => void> {
  let release: () => void = () => undefined
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(MAIN_BUNDLE, async (route: Route) => {
    await released
    await route.fallback()
  })
  return release
}

/**
 * Holds the landing route's chunk until `release` is called: the static page is all there is (the app waits for it, however long)
 * and, unlike with the main script held, the document has loaded, so the browser has made its own jump to the address's fragment.
 * That jump is instant on a first load (public/theme-init.js) and is where a document is when the app starts.
 */
async function holdLandingChunk(page: Page): Promise<() => void> {
  let release: () => void = () => undefined
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(LANDING_CHUNK, async (route: Route) => {
    await released
    await route.fallback()
  })
  return release
}

/** Opens `address` with the app held back: the static page, with the browser's own fragment position when it is on the landing page. */
async function openStatic(page: Page, address: string): Promise<() => void> {
  const landing = address.startsWith('/#')
  const release = landing ? await holdLandingChunk(page) : await holdMainBundle(page)
  await page.goto(address, { waitUntil: landing ? 'load' : 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  if (landing) {
    // The browser's own jump to the fragment has happened and the document is still.
    await expect
      .poll(() => page.evaluate(() => Math.abs(Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999) - 96)), { timeout: 10_000 })
      .toBeLessThan(2)
  }
  return release
}

test.beforeEach(async ({ page }) => {
  await mockApi(page, { demo: 'shipped' })
})

test('a landing chunk that cannot load reaches the recovery screen, never a dead static page', async ({ page }) => {
  // The one automatic reload is already used, so the recovery screen is what the visitor gets.
  await page.addInitScript((key) => {
    window.sessionStorage.setItem(key, '1')
  }, CHUNK_RELOAD_KEY)
  await page.route(LANDING_CHUNK, (route: Route) => route.abort('failed'))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toBeVisible()
})

test('a slow landing chunk, however slow, still hydrates without a mismatch', async ({ page }) => {
  test.setTimeout(60_000)
  const problems = problemsOf(page)
  await page.route(LANDING_CHUNK, async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, 11_000))
    await route.fallback()
  })
  await page.goto('/')
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible({ timeout: 30_000 })
  expect(problems).toEqual([])
})

for (const path of ['/sign-in', '/confirm', '/forgot-password']) {
  test(`${path} reloaded with the route state a redirect left is rendered from scratch, without an error`, async ({ page }) => {
    const problems = problemsOf(page)
    await page.goto(path)
    await page.evaluate(() => {
      window.history.replaceState({ usr: { expired: true, from: '/app/progress', email: 'dana@example.com' }, key: 'k', idx: 0 }, '')
    })
    await page.reload()
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.waitForTimeout(500)
    expect(problems).toEqual([])
    await expect(page.locator('head title')).toHaveCount(1)
  })
}

test("a prerendered page served at another address keeps one set of head tags, the address's own", async ({ page }) => {
  // What the legacy rule does before the cutover: the home page's file for any address.
  await page.route('**/privacy', (route: Route) => route.fulfill({ status: 200, contentType: 'text/html', body: readFileSync(`${BUILT_SITE}index.html`, 'utf8') }))
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await expect(page).toHaveTitle('Privacy · PhishAI')
  await expect(page.locator('head title')).toHaveCount(1)
  await expect(page.locator('meta[name="description"]')).toHaveCount(1)
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', /\/privacy$/)
  await expect(page.locator('meta[property="og:title"]')).toHaveCount(1)
})

test("a page's file name is not its address: it goes to the address, in the hosting and in the router", async ({ page, request, baseURL }) => {
  // The hosting: a 301 for every page's file name.
  const response = await request.get(`${baseURL}/privacy.html`, { maxRedirects: 0 })
  expect(response.status()).toBe(301)
  expect(response.headers().location).toBe('/privacy')
  // The router, for a host that serves the file at its name (the legacy rewrite before the cutover): the same replace navigation.
  await page.route(/\/privacy\.html/, (route: Route) => route.fulfill({ status: 200, contentType: 'text/html', body: readFileSync(`${BUILT_SITE}privacy.html`, 'utf8') }))
  await page.goto('/privacy.html?x=1#main')
  await expect(page).toHaveURL(/\/privacy\?x=1#main$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await expect(page.locator('head title')).toHaveCount(1)
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
  await expect(page.locator('meta[name="description"]')).toHaveCount(1)
})

test('robots follows the route: no noindex is left on a page reached by a redirect', async ({ page }) => {
  // /waitlist is a redirect in open mode (its shell says noindex); /sign-up is the page that is listed.
  await page.goto('/waitlist')
  await expect(page).toHaveURL(/\/sign-up$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Create your account' })).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveCount(0)
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', /\/sign-up$/)
})

test('one robots tag on an unknown address, and on the sign in a signed out /app leads to', async ({ page }) => {
  await page.goto('/a-link-that-does-not-exist')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
  await page.goto('/app/progress')
  await expect(page).toHaveURL(/\/sign-in$/)
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
})

test('a signed in visitor sees Open the app from the first paint, and nothing in the header moves when the app starts', async ({ page }, testInfo) => {
  // A phone keeps the account link in the menu, so only the wide bar shows its wording.
  const wide = !testInfo.project.name.startsWith('phone')
  await signIn(page)
  const release = await holdMainBundle(page)
  await page.goto('/', { waitUntil: 'commit' })
  const header = page.getByRole('banner')
  if (wide) {
    await expect(header.getByRole('link', { name: 'Open the app' }).first()).toBeVisible()
    await expect(header.getByRole('link', { name: 'Sign in' }).first()).toBeHidden()
  }
  // Where every visible control of the header is (a phone shows fewer of them, in the bar).
  const places = async () =>
    header.locator('a, button').evaluateAll((elements) =>
      elements
        .map((element) => element.getBoundingClientRect())
        .filter((box) => box.width > 0 && box.height > 0)
        .map((box) => [box.x, box.y, box.width, box.height]),
    )
  await expect(header.getByRole('link', { name: 'PhishAI home' })).toBeVisible()
  // Styled: the stylesheets have arrived (the boxes of an unstyled header are not the header's).
  await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
  const before = await places()
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.waitForTimeout(800)
  const after = await places()
  // A few pixels are the web font arriving; the swap of Sign in for Open the app moved the bar by about 22.
  expect(before.length).toBeGreaterThan(1)
  expect(after).toHaveLength(before.length)
  for (const [index, box] of before.entries()) {
    for (const [axis, value] of box.entries()) expect(Math.abs((after[index]?.[axis] ?? Number.NaN) - value), `control ${String(index)} axis ${String(axis)}`).toBeLessThan(4)
  }
  if (wide) await expect(header.getByRole('link', { name: 'Open the app' }).first()).toBeVisible()
})

test("the footer year is the visitor's, without a mismatch", async ({ page }) => {
  const problems = problemsOf(page)
  await page.clock.install({ time: new Date('2099-06-01T12:00:00Z') })
  await page.goto('/privacy')
  await expect(page.getByRole('contentinfo')).toContainText('© 2099 PhishAI')
  expect(problems).toEqual([])
})

test('the theme control is named for what it does only once it can do it', async ({ page }) => {
  const release = await holdMainBundle(page)
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('button', { name: 'Switch theme' })).toBeVisible()
  release()
  await expect(page.getByRole('button', { name: /^Switch to (light|dark) theme$/ })).toBeVisible()
})

test('with the app slow or never arriving, every section of the static page is visible', async ({ page }) => {
  await holdMainBundle(page)
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForTimeout(500)
  const hidden = await page.locator('.reveal').evaluateAll((elements) => elements.filter((element) => getComputedStyle(element).opacity !== '1').length)
  expect(hidden).toBe(0)
  await expect(page.getByRole('heading', { name: 'What is PhishAI?' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
})

test('once the app has looked, sections below the screen wait for their turn and those on screen stay', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('.reveal[data-revealed="false"]').first()).toBeAttached()
  await page.waitForTimeout(1000)
  const onScreenHidden = await page.locator('.reveal').evaluateAll(
    (elements) =>
      elements.filter((element) => {
        const box = element.getBoundingClientRect()
        return box.top < window.innerHeight && box.bottom > 0 && getComputedStyle(element).opacity !== '1'
      }).length,
  )
  expect(onScreenHidden).toBe(0)
})

test('a page rendered from scratch keeps the static page, and its title, until the replacement is ready', async ({ page }) => {
  // Route state a redirect left makes the app render from scratch; the landing code arrives late.
  await page.goto('/')
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
  })
  await page.route(/\/assets\/LandingPage-[\w-]+\.js$/, async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, 2500))
    await route.fallback()
  })
  await page.reload({ waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForTimeout(1500)
  // Still the readable static page, with its title, while the code loads.
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  expect(await page.title()).not.toBe('')
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible({ timeout: 15_000 })
})

test('a page has one address: the other spellings are not found, in the router and in the metadata', async ({ page }) => {
  for (const path of ['/privacy/', '/PRIVACY']) {
    const response = await page.goto(path)
    expect(response?.status(), path).toBe(404)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('This link leads nowhere')
    await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
    await expect(page).toHaveTitle('Page not found · PhishAI')
  }
})

test('signing out removes the stored session, and so the header hint', async ({ page }, testInfo) => {
  await signIn(page)
  await page.goto('/app')
  if (testInfo.project.name.startsWith('phone')) {
    await page.getByRole('button', { name: 'Open menu' }).click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(/\/$/)
  const keys = await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.LastAuthUser')))
  expect(keys).toEqual([])
  await expect(page.locator('html')).not.toHaveAttribute('data-session', /.*/)
})

test('a stored key of another client is not a session hint', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('CognitoIdentityServiceProvider.someoneelse.LastAuthUser', 'x')
  })
  const release = await holdMainBundle(page)
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('html')).not.toHaveAttribute('data-session', /.*/)
  release()
})

test('a signed in visitor causes no layout shift on the landing page', async ({ page }) => {
  await signIn(page)
  await page.addInitScript(() => {
    const holder = { value: 0 }
    Object.assign(window, { __shift: holder })
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean })[]) if (!entry.hadRecentInput) holder.value += entry.value
    }).observe({ type: 'layout-shift', buffered: true })
  })
  await page.goto('/', { waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForTimeout(1500)
  const shift = await page.evaluate(() => (window as unknown as { __shift: { value: number } }).__shift.value)
  expect(shift).toBeLessThan(0.01)
})

test('rendering from scratch over the static landing page keeps its sections, not an empty placeholder, until their code is ready', async ({ page }) => {
  await page.goto('/')
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
  })
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(/\/assets\/BelowTheFold-[\w-]+\.js$/, async (route: Route) => {
    await held
    await route.fallback()
  })
  await page.reload({ waitUntil: 'commit' })
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
  await page.waitForTimeout(1500)
  // Still the readable static sections while the code for them is held.
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'What is PhishAI?' })).toBeVisible()
  await expect(page.locator('.below-the-fold-pending')).toHaveCount(0)
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
  await expect(page.locator('.below-the-fold-pending')).toHaveCount(0)
})

const scrollNow = (page: Page) => page.evaluate(() => Math.round(window.scrollY))

/** Where the document rests: read again until it has not moved for a few hundred milliseconds (a wheel or key press scrolls smoothly, and slowly on a busy machine). */
async function restingPosition(page: Page): Promise<number> {
  let last = await scrollNow(page)
  let still = 0
  for (let step = 0; step < 50 && still < 3; step++) {
    await page.waitForTimeout(150)
    const now = await scrollNow(page)
    still = now === last ? still + 1 : 0
    last = now
  }
  return last
}

/** Waits until the document is no longer at `start`: the gesture really moved the page (a test that moved nothing proves nothing). */
async function expectMovedFrom(page: Page, start: number) {
  await expect.poll(() => scrollNow(page), { timeout: 5000 }).not.toBe(start)
}

/** The ways a visitor moves a page, as the browser receives them; each asserts that it moved the page. */
const MOVES: Record<string, (page: Page) => Promise<void>> = {
  'with the wheel': async (page) => {
    const start = await scrollNow(page)
    await page.mouse.move(200, 300)
    await page.mouse.wheel(0, 700)
    await expectMovedFrom(page, start)
  },
  'with the keyboard': async (page) => {
    const start = await scrollNow(page)
    await page.keyboard.press('PageDown')
    await page.keyboard.press('PageDown')
    await expectMovedFrom(page, start)
  },
  'with a scrollbar style jump': async (page) => {
    const start = await scrollNow(page)
    await page.evaluate(() => {
      window.scrollTo({ top: 650, behavior: 'instant' })
    })
    await expectMovedFrom(page, start)
    expect(await scrollNow(page)).toBe(650)
  },
  'back to the top': async (page) => {
    const start = await scrollNow(page)
    await page.mouse.move(200, 300)
    await page.mouse.wheel(0, 900)
    await expectMovedFrom(page, start)
    await page.mouse.wheel(0, -30_000)
    await expect.poll(() => scrollNow(page), { timeout: 5000 }).toBe(0)
  },
  'not at all': () => Promise.resolve(),
}

for (const address of ['/#faq', '/privacy#main']) {
  for (const [how, move] of Object.entries(MOVES)) {
    test(`taking over ${address} does not move a visitor who scrolled ${how}`, async ({ page }) => {
      // A visitor back at the very top of a page whose fragment names a section further down, before the page has finished loading,
      // cannot be told from the browser not having reached the fragment yet: the app takes them to the fragment, the one remaining
      // ambiguity (docs/discoverability.md). Registered as a skip, so the manifest and the coverage guards see it.
      test.skip(
        address === '/#faq' && how === 'back to the top',
        'A document at scroll position 0 on a fragment address is indistinguishable from the browser not yet having scrolled to the fragment: the app takes it to the fragment (documented limitation).',
      )
      const release = await openStatic(page, address)
      await move(page)
      const before = await restingPosition(page)
      release()
      await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
      await page.waitForTimeout(1500)
      // A visitor still where the fragment put the document keeps its section in place while the layout above settles (landing-navigation.spec.ts).
      if (address === '/#faq' && how === 'not at all') {
        const top = await page.evaluate(() => Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999))
        expect(Math.abs(top - 96)).toBeLessThan(12)
        return
      }
      // The app took over and did not scroll: the position the document had is the position it has, give or take the few pixels
      // the browser's own scroll anchoring moves it by when the stylesheet of the sections arrives (thousands, the FAQ's place, would be the app).
      expect(Math.abs((await scrollNow(page)) - before)).toBeLessThan(24)
    })
  }
}

/** Where on the static /#faq page a visitor stops, relative to where the fragment put the document (`target`), and where the app leaves them. */
const POSITIONS: { label: string; at: (target: number) => number; keptByTheApp: boolean }[] = [
  { label: 'at the top (0)', at: () => 0, keptByTheApp: false },
  { label: 'one pixel down', at: () => 1, keptByTheApp: false },
  { label: '100 pixels down', at: () => 100, keptByTheApp: true },
  { label: '151 pixels down', at: () => 151, keptByTheApp: true },
  { label: '100 pixels above the fragment', at: (target) => target - 100, keptByTheApp: true },
  { label: 'exactly at the fragment', at: (target) => target, keptByTheApp: false },
]

for (const { label, at, keptByTheApp } of POSITIONS) {
  test(`taking over /#faq from a document ${label} ${keptByTheApp ? 'leaves it there' : 'keeps the FAQ in its place'}`, async ({ page }) => {
    const release = await openStatic(page, '/#faq')
    // Where the fragment puts a document (the element's place below its scroll margin).
    const target = await page.evaluate(() => {
      const element = document.getElementById('faq')
      if (!element) return -1
      return Math.round(element.getBoundingClientRect().top + window.scrollY - (parseFloat(getComputedStyle(element).scrollMarginTop) || 0))
    })
    expect(target).toBeGreaterThan(1000)
    const jump = (top: number) =>
      page.evaluate((y) => {
        window.scrollTo({ top: y, behavior: 'instant' })
        return Math.round(window.scrollY)
      }, top)
    const wanted = at(target)
    if (wanted === 0) {
      // Down and back up: the gesture moved the page, and it rests at the very top again.
      expect(await jump(500)).toBe(500)
      expect(await jump(0)).toBe(0)
    } else {
      // The gesture moved the page from where the browser put it (the fragment) to where this case says the visitor stops.
      expect(await jump(wanted)).toBe(wanted)
    }
    const before = await restingPosition(page)
    expect(Math.abs(before - wanted)).toBeLessThan(2)
    release()
    await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
    await page.waitForTimeout(1500)
    if (keptByTheApp) {
      expect(Math.abs((await scrollNow(page)) - before)).toBeLessThan(24)
    } else {
      // At the fragment, or at the very top where the browser cannot be told from not having arrived yet: the FAQ is in its place.
      const top = await page.evaluate(() => Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999))
      expect(Math.abs(top - 96)).toBeLessThan(12)
    }
  })
}

test('the first load jumps to the fragment at once, and smooth scrolling applies again after the takeover', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  const release = await holdMainBundle(page)
  await page.goto('/#faq', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  const behavior = () => page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior)
  await expect(page.locator('html')).toHaveAttribute('data-first-load', '')
  expect(await behavior()).toBe('auto')
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expect(page.locator('html')).not.toHaveAttribute('data-first-load', /.*/)
  expect(await behavior()).toBe('smooth')
})

test('before the app is interactive no focus target in the facts is invisible: tabbing through the section shows what has the focus', async ({ page }) => {
  // The route's code held: the static page is all there is, and no script of the app moves a fact on stage.
  await holdLandingChunk(page)
  await page.goto('/', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.locator('#why-it-matters .stakes-source').first().focus()
  const seen: string[] = []
  for (let step = 0; step < 40; step++) {
    const state = await page.evaluate(() => {
      const element = document.activeElement
      if (!element?.closest('#why-it-matters')) return { inside: false, visible: true, text: '' }
      let opacity = 1
      for (let node: Element | null = element; node; node = node.parentElement) opacity *= Number(getComputedStyle(node).opacity)
      const box = element.getBoundingClientRect()
      return { inside: true, visible: opacity > 0.9 && box.width > 0 && box.height > 0, text: element.textContent.trim().slice(0, 40) }
    })
    if (!state.inside) break
    seen.push(state.text)
    expect(state.visible, `"${state.text}" has the focus and cannot be seen`).toBe(true)
    await page.keyboard.press('Tab')
  }
  expect(seen.length).toBeGreaterThan(4)
})

test('after the takeover a focused source link does not hold its fact over the one on stage', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.startsWith('phone'), 'On a phone the facts are a row of cards, all shown.')
  await page.goto('/')
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  const section = page.locator('#why-it-matters')
  await expect(section).toHaveAttribute('data-layout', 'pinned')
  const beats = section.locator('.stakes-beat')
  await beats.first().locator('.stakes-source').first().focus()
  // The reader scrolls on to the second fact while the first fact's link keeps the focus.
  await page.evaluate(() => {
    const track = document.querySelector<HTMLElement>('.stakes-track')
    const stage = document.querySelector<HTMLElement>('.stakes-pin')
    if (!track || !stage) throw new Error('No stakes stage.')
    let top = 0
    for (let node: HTMLElement | null = track; node; node = node.offsetParent as HTMLElement | null) top += node.offsetTop
    const start = top - (Number.parseFloat(getComputedStyle(stage).top) || 0)
    window.scrollTo({ top: start + (track.offsetHeight - stage.offsetHeight) * 0.3, behavior: 'instant' })
  })
  await expect(beats.nth(1)).toHaveAttribute('data-state', 'active')
  await expect.poll(() => beats.nth(1).evaluate((element) => getComputedStyle(element).opacity)).toBe('1')
  // The link still has the focus, and its fact gives way to the one on stage.
  expect(await beats.first().evaluate((element) => element.contains(document.activeElement))).toBe(true)
  await expect.poll(() => beats.first().evaluate((element) => getComputedStyle(element).opacity)).toBe('0')
})

for (const holdMs of [8000, 11_000]) {
  test(`a takeover that completes after ${String(holdMs / 1000)} seconds on /#faq keeps the instant jump and the position`, async ({ page }) => {
    test.setTimeout(60_000)
    await page.route(LANDING_CHUNK, async (route: Route) => {
      await new Promise((resolve) => setTimeout(resolve, holdMs))
      await route.fallback()
    })
    await page.goto('/#faq', { waitUntil: 'load' })
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect.poll(() => page.evaluate(() => Math.abs(Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999) - 96)), { timeout: 10_000 }).toBeLessThan(2)
    // The app has begun and owns the attribute: the bootstrap's six second timer does not take it away while the takeover is pending.
    await page.waitForTimeout(6800)
    await expect(page.locator('html')).toHaveAttribute('data-first-load', '')
    await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible({ timeout: 20_000 })
    await page.waitForTimeout(1500)
    const top = await page.evaluate(() => Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999))
    expect(Math.abs(top - 96)).toBeLessThan(12)
    await expect(page.locator('html')).not.toHaveAttribute('data-first-load', /.*/, { timeout: 10_000 })
  })
}

test('after the takeover a client side navigation to /#faq settles on the FAQ', async ({ page }) => {
  await page.goto('/privacy')
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.getByRole('banner').getByRole('link', { name: 'FAQ' }).first().or(page.getByRole('button', { name: 'Open menu' })).first().click()
  const menu = page.getByRole('dialog', { name: 'Menu' })
  if (await menu.isVisible()) await menu.getByRole('link', { name: 'FAQ' }).click()
  await expect(page).toHaveURL(/\/#faq$/)
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
  // The FAQ is in view: its top is on the screen, below the floating header's edge, not merely "less than 200" (a large negative value is the FAQ scrolled past).
  await expect
    .poll(
      async () =>
        page.evaluate(() => {
          const top = Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 9999)
          return top >= 0 && top < 200
        }),
      { timeout: 15_000 },
    )
    .toBe(true)
})

test('rendering from scratch keeps the position the document had', async ({ page }) => {
  await page.goto('/privacy')
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
  })
  const release = await holdMainBundle(page)
  await page.reload({ waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await page.mouse.move(200, 300)
  await page.mouse.wheel(0, 800)
  await page.waitForTimeout(300)
  const before = await page.evaluate(() => Math.round(window.scrollY))
  expect(before).toBeGreaterThan(300)
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.waitForTimeout(800)
  expect(Math.abs((await page.evaluate(() => Math.round(window.scrollY))) - before)).toBeLessThan(2)
})

test('the static sections are never absent while the app replaces them, not only at two sampled moments', async ({ page }) => {
  await page.addInitScript(() => {
    const seen: { faq: boolean; pending: boolean }[] = []
    Object.assign(window, { __sections: seen })
    new MutationObserver(() => {
      if (!document.getElementById('root')) return
      seen.push({ faq: document.getElementById('faq') !== null, pending: document.querySelector('.below-the-fold-pending') !== null })
    }).observe(document, { childList: true, subtree: true })
  })
  await page.goto('/')
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
    ;(window as unknown as { __sections: unknown[] }).__sections.length = 0
  })
  await page.reload({ waitUntil: 'load' })
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.waitForTimeout(1500)
  const seen = await page.evaluate(() => (window as unknown as { __sections: { faq: boolean; pending: boolean }[] }).__sections)
  expect(seen.length).toBeGreaterThan(0)
  const firstWithFaq = seen.findIndex((entry) => entry.faq)
  expect(firstWithFaq).toBeGreaterThanOrEqual(0)
  expect(seen.slice(firstWithFaq).filter((entry) => !entry.faq || entry.pending)).toEqual([])
})

test('a preload that never finishes does not leave a readable page with inert controls', async ({ page }) => {
  test.setTimeout(60_000)
  await page.goto('/')
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
  })
  await page.route(/\/assets\/BelowTheFold-[\w-]+\.js$/, () => new Promise(() => undefined))
  await page.reload({ waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  // After the bound the app starts anyway: its controls work.
  const toggle = page.getByRole('button', { name: /^Switch to (light|dark) theme$/ })
  await expect(toggle).toBeVisible({ timeout: 15_000 })
  const before = await page.evaluate(() => document.documentElement.dataset.theme)
  await toggle.click()
  await expect.poll(() => page.evaluate(() => document.documentElement.dataset.theme)).not.toBe(before)
})

/** The two ways the app takes over the landing page: it hydrates a pristine visit, or (route state kept) renders from scratch. */
const TAKEOVERS = [
  { how: 'hydration', prepare: (): Promise<void> => Promise.resolve() },
  {
    how: 'rendering from scratch',
    prepare: async (page: Page) => {
      await page.evaluate(() => {
        window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
      })
    },
  },
]

/** Records, at every change to the document, whether the page lost its readable content (no headings or buttons under the root, or the empty loading fallback). */
const WATCH_FOR_BLANK = () => {
  const blanks: string[] = []
  let readable = false
  Object.assign(window, { __blanks: blanks })
  new MutationObserver(() => {
    const root = document.getElementById('root')
    if (!root?.hasChildNodes()) return
    // The page is parsed in pieces: the watch starts once the whole static page has been readable.
    const complete = root.querySelectorAll('h1').length > 0 && root.querySelectorAll('button').length > 0 && root.querySelector('#faq') !== null
    if (!readable) {
      readable = complete
      return
    }
    if (root.querySelector('[aria-busy="true"].min-h-svh') || root.querySelectorAll('h1, h2').length === 0 || root.querySelectorAll('button').length === 0) {
      blanks.push(root.innerHTML.slice(0, 80))
    }
  }).observe(document, { childList: true, subtree: true })
}

for (const { how, prepare } of TAKEOVERS) {
  test(`a landing route chunk held past the bound leaves the static page as it is, then the app takes over (${how})`, async ({ page }) => {
    test.setTimeout(60_000)
    const problems = problemsOf(page)
    await page.addInitScript(WATCH_FOR_BLANK)
    await page.goto('/')
    await prepare(page)
    let release: () => void = () => undefined
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    await page.route(LANDING_CHUNK, async (route: Route) => {
      await held
      await route.fallback()
    })
    await page.evaluate(() => {
      ;(window as unknown as { __blanks: string[] }).__blanks.length = 0
    })
    await page.reload({ waitUntil: 'commit' })
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    // Well past the four second bound on the sections: the route's own code is not optional.
    await page.waitForTimeout(6500)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'What is PhishAI?' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
    await expect(page.getByRole('contentinfo').getByRole('link', { name: 'Privacy' })).toBeVisible()
    await expect(page.locator('[aria-busy="true"]')).toHaveCount(0)
    // The static page is still the original one: nothing has taken over yet.
    await expect(page.getByRole('button', { name: /^Switch to/ })).toHaveCount(0)
    expect(await page.evaluate(() => (window as unknown as { __blanks: string[] }).__blanks)).toEqual([])
    release()
    await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
    expect(await page.evaluate(() => (window as unknown as { __blanks: string[] }).__blanks)).toEqual([])
    // The route's chunk was only slow: no error, in particular no hydration mismatch (React error 418).
    expect(problems.filter((problem) => !problem.includes('Failed to load resource'))).toEqual([])
  })

  test(`a landing route chunk that fails reaches the recovery screen (${how})`, async ({ page }) => {
    await page.addInitScript((key) => {
      window.sessionStorage.setItem(key, '1')
    }, CHUNK_RELOAD_KEY)
    await page.goto('/')
    await prepare(page)
    await page.route(LANDING_CHUNK, (route: Route) => route.abort('failed'))
    await page.reload()
    await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toBeVisible()
  })

  test(`the static sections are never absent while the app takes over, with their code slow to arrive (${how})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.addInitScript(() => {
      const seen: { faq: boolean; pending: boolean }[] = []
      Object.assign(window, { __sections: seen })
      new MutationObserver(() => {
        if (!document.getElementById('root')) return
        seen.push({ faq: document.getElementById('faq') !== null, pending: document.querySelector('.below-the-fold-pending') !== null })
      }).observe(document, { childList: true, subtree: true })
    })
    await page.goto('/')
    await prepare(page)
    await page.route(/\/assets\/BelowTheFold-[\w-]+\.js$/, async (route: Route) => {
      await new Promise((resolve) => setTimeout(resolve, 1200))
      await route.fallback()
    })
    await page.evaluate(() => {
      ;(window as unknown as { __sections: unknown[] }).__sections.length = 0
    })
    await page.reload({ waitUntil: 'load' })
    await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible({ timeout: 15_000 })
    await page.waitForTimeout(1500)
    const seen = await page.evaluate(() => (window as unknown as { __sections: { faq: boolean; pending: boolean }[] }).__sections)
    expect(seen.length).toBeGreaterThan(0)
    const firstWithFaq = seen.findIndex((entry) => entry.faq)
    expect(firstWithFaq).toBeGreaterThanOrEqual(0)
    expect(seen.slice(firstWithFaq).filter((entry) => !entry.faq || entry.pending)).toEqual([])
  })
}

test('on the hydration path too, sections code that is late past the bound leaves working controls, the sections pending until it arrives', async ({ page }) => {
  test.setTimeout(60_000)
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(/\/assets\/BelowTheFold-[\w-]+\.js$/, async (route: Route) => {
    await held
    await route.fallback()
  })
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
  // After the bound the app starts anyway: its controls work. The sections' code is optional, so what is documented happens:
  // the hero is the app's, and the sections show their pending placeholder in the static sections' place until the code arrives.
  const toggle = page.getByRole('button', { name: /^Switch to (light|dark) theme$/ })
  await expect(toggle).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.below-the-fold-pending')).toHaveCount(1)
  const before = await page.evaluate(() => document.documentElement.dataset.theme)
  await toggle.click()
  await expect.poll(() => page.evaluate(() => document.documentElement.dataset.theme)).not.toBe(before)
  release()
  await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.below-the-fold-pending')).toHaveCount(0)
})

test('a host that serves app.html at its name gets /app, as the hosting does', async ({ page }) => {
  await page.route(/\/app\.html/, (route: Route) => route.fulfill({ status: 200, contentType: 'text/html', body: readFileSync(`${BUILT_SITE}app.html`, 'utf8') }))
  await page.goto('/app.html')
  await expect(page).toHaveURL(/\/sign-in$/)
})
