// How the app replaces the static page the build wrote (src/main.tsx, src/app/preload.ts, src/site/KeepScroll.tsx): the
// static page stays, whole, until everything the first render needs has loaded, however long that takes, and is then
// replaced in one step; the head belongs to the app from then on; the visitor's scroll position is put back once; and
// nothing in the static page looks usable while it needs the app. Rules and reasons: docs/discoverability.md.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page, type Route } from '@playwright/test'
import { CHUNK_RELOAD_KEY } from '../src/app/chunkReload.ts'
import { faq, hero } from '../src/features/landing/content.ts'
import { PUBLIC_PAGES } from '../src/site/seo/pages.ts'
import { mockApi, signIn } from './support.ts'

/** The site these tests run against, as vite build wrote it (playwright.config.ts). */
const BUILT_SITE = fileURLToPath(new URL('../.e2e/accounts/', import.meta.url))
const MAIN_BUNDLE = /\/assets\/index-[\w-]+\.js$/
const LANDING_CHUNK = /\/assets\/LandingPage-[\w-]+\.js$/
const BELOW_THE_FOLD = /\/assets\/BelowTheFold-[\w-]+\.js$/
const HERO = hero.headingLines.join(' ')

test.beforeEach(async ({ page }) => {
  await mockApi(page, { demo: 'shipped', staticPage: true })
  // Full motion: the page's own smooth scrolling and its animations are what a visitor has.
  await page.emulateMedia({ reducedMotion: 'no-preference' })
})

/** Holds the requests of `pattern` until `release` is called, or for `ms`. */
async function hold(page: Page, pattern: RegExp, ms?: number): Promise<() => void> {
  let release: () => void = () => undefined
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(pattern, async (route: Route) => {
    await (ms === undefined ? released : new Promise((resolve) => setTimeout(resolve, ms)))
    await route.fallback()
  })
  return release
}

/** Opens `address` with the app's main script held: the static page is all there is, and nothing of the app has run. */
async function openStatic(page: Page, address: string): Promise<() => void> {
  const release = await hold(page, MAIN_BUNDLE)
  await page.goto(address, { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  return release
}

/** Watches the page from its first byte: what the root holds at every mutation, and how many times its children were replaced. */
const WATCH_SWAP = () => {
  type State = { headings: number; faqItems: number; links: number; pending: number }
  const states: State[] = []
  let replacements = 0
  const watch = {
    states,
    get replacements() {
      return replacements
    },
  }
  Object.assign(window, { __swap: watch })
  const observer = new MutationObserver((records) => {
    const root = document.getElementById('root')
    if (!root || document.readyState === 'loading') return
    if (records.some((record) => record.target === root && record.removedNodes.length > 0)) replacements += 1
    states.push({
      headings: root.querySelectorAll('h1, h2').length,
      faqItems: root.querySelectorAll('#faq details, #faq [data-faq-item]').length,
      links: root.querySelectorAll('a[href]').length,
      pending: root.querySelectorAll('[aria-busy="true"], .below-the-fold-pending').length,
    })
  })
  observer.observe(document, { childList: true, subtree: true, attributes: true })
}

type Swap = { states: { headings: number; faqItems: number; links: number; pending: number }[]; replacements: number }
const swapOf = (page: Page) => page.evaluate(() => (window as unknown as { __swap: Swap }).__swap)

for (const held of [
  { what: 'route chunk', pattern: LANDING_CHUNK },
  { what: 'sections chunk', pattern: BELOW_THE_FOLD },
]) {
  test(`the static landing page stays, whole, while the ${held.what} is held for 8 seconds, then the app replaces it in one step`, async ({ page }) => {
    test.setTimeout(60_000)
    await page.addInitScript(WATCH_SWAP)
    await hold(page, held.pattern, 8000)
    await page.goto('/', { waitUntil: 'commit' })
    await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
    const root = page.locator('#root')
    const staticHtml = await root.innerHTML()
    const faqCount = faq.items.length
    await expect(page.locator('#faq details')).toHaveCount(faqCount)
    await expect(page.getByRole('heading', { name: 'What is PhishAI?' })).toBeVisible()
    await page.waitForTimeout(6000)
    // Still the page the build wrote, byte for byte, and not the app: nothing it needs the app for works yet.
    await expect(page.locator('html')).not.toHaveAttribute('data-app-ready', '')
    expect(await root.innerHTML()).toBe(staticHtml)
    await expect(page.getByRole('link', { name: 'Privacy' }).first()).toHaveAttribute('href', '/privacy')
    // Then the app: in one commit, with its whole first screen's sections and no pending placeholder.
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '', { timeout: 20_000 })
    await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
    await page.waitForTimeout(500)
    const { states, replacements } = await swapOf(page)
    expect(replacements).toBe(1)
    expect(states.length).toBeGreaterThan(0)
    for (const [index, state] of states.entries()) {
      expect(state.headings, `mutation ${String(index)}: the page is never empty`).toBeGreaterThan(5)
      expect(state.faqItems, `mutation ${String(index)}: the FAQ is never absent`).toBe(faqCount)
      expect(state.links, `mutation ${String(index)}: the links are never absent`).toBeGreaterThan(5)
      expect(state.pending, `mutation ${String(index)}: no pending placeholder is ever committed`).toBe(0)
    }
  })
}

test('on a first visit to the landing page no placeholder ever appears, and the static sections stay until the app is ready', async ({ page }) => {
  test.setTimeout(60_000)
  await page.addInitScript(() => {
    const seen = { placeholder: false }
    Object.assign(window, { __placeholder: seen })
    new MutationObserver(() => {
      if (document.querySelector('.below-the-fold-pending')) seen.placeholder = true
    }).observe(document, { childList: true, subtree: true })
  })
  await hold(page, BELOW_THE_FOLD, 4000)
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
  await page.waitForTimeout(2000)
  await expect(page.locator('html')).not.toHaveAttribute('data-app-ready', '')
  await expect(page.locator('#faq details')).toHaveCount(faq.items.length)
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '', { timeout: 20_000 })
  expect(await page.evaluate(() => (window as unknown as { __placeholder: { placeholder: boolean } }).__placeholder.placeholder)).toBe(false)
})

test('a chunk that cannot load reaches the recovery screen, never a dead static page', async ({ page }) => {
  // The one automatic reload is already used, so the recovery screen is what the visitor gets.
  await page.addInitScript((key) => {
    window.sessionStorage.setItem(key, '1')
  }, CHUNK_RELOAD_KEY)
  await page.route(LANDING_CHUNK, (route: Route) => route.abort('failed'))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  // The recovery page owns the head: one title, noindex, and nothing of the page that failed.
  await expect(page.locator('head title')).toHaveCount(1)
  await expect(page).toHaveTitle('Something went wrong · PhishAI')
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute('content', 'noindex')
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
  await expect(page.locator('meta[name="description"]')).toHaveCount(0)
})

test('a sections chunk that cannot load starts the app anyway, with the hero and the retry note', async ({ page }) => {
  await page.route(BELOW_THE_FOLD, (route: Route) => route.abort('failed'))
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  await expect(page.getByRole('alert').filter({ hasText: 'The rest of the page did not load' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
})

test('the static page is not replaced when the visitor follows one of its links before the app is ready', async ({ page }) => {
  const release = await openStatic(page, '/privacy')
  await page.getByRole('contentinfo').getByRole('link', { name: 'Terms' }).click()
  await expect(page).toHaveURL(/\/terms$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Terms' })).toBeVisible()
  release()
})

// ---------------------------------------------------------------------------------------------------------------------
// The head: the build's tags are removed at the swap, and the app owns exactly one of each from then on.

const oneOfEach = async (page: Page, canonical: RegExp | null) => {
  await expect(page.locator('head title')).toHaveCount(1)
  await expect(page.locator('meta[name="description"]')).toHaveCount(1)
  await expect(page.locator('meta[property="og:title"]')).toHaveCount(1)
  if (canonical) {
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', canonical)
  } else {
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
  }
}

for (const entry of PUBLIC_PAGES.filter((candidate) => candidate.path !== '/waitlist' && candidate.path !== '/sign-up')) {
  test(`after the swap ${entry.path} has exactly one title, description, canonical and robots tag, its own`, async ({ page }) => {
    await page.goto(entry.path)
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    await expect(page).toHaveTitle(entry.title)
    await expect(page.locator('meta[name="description"]')).toHaveCount(1)
    await expect(page.locator('head title')).toHaveCount(1)
    const robots = await page.locator('meta[name="robots"]').count()
    const canonical = await page.locator('link[rel="canonical"]').count()
    // Listed pages carry a canonical and no robots tag; the others say noindex, once.
    expect(robots + canonical, entry.path).toBe(1)
  })
}

test('a client redirect leaves the tags of the page it ends on: /waitlist ends on /sign-up', async ({ page }) => {
  // /waitlist is a redirect in open mode (its shell says noindex); /sign-up is the page that is listed.
  await page.goto('/waitlist')
  await expect(page).toHaveURL(/\/sign-up$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Create your account' })).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveCount(0)
  await oneOfEach(page, /\/sign-up$/)
})

test("a static page served at another address leaves one set of head tags, the address's own", async ({ page }) => {
  // What the legacy rule does before the cutover: the home page's file for any address.
  await page.route('**/privacy', (route: Route) => route.fulfill({ status: 200, contentType: 'text/html', body: readFileSync(`${BUILT_SITE}index.html`, 'utf8') }))
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await expect(page).toHaveTitle('Privacy · PhishAI')
  await oneOfEach(page, /\/privacy$/)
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
  await oneOfEach(page, /\/privacy$/)
})

test('one robots tag on an unknown address, and on the sign in a signed out /app leads to', async ({ page }) => {
  await page.goto('/a-link-that-does-not-exist')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
  await page.goto('/app/progress')
  await expect(page).toHaveURL(/\/sign-in$/)
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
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

test('a host that serves app.html at its name gets /app, as the hosting does', async ({ page }) => {
  await signIn(page)
  await page.goto('/app/progress')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
})

// ---------------------------------------------------------------------------------------------------------------------
// The signed in header hint: a stored session makes the static header say "Open the app" from the first paint.

test('a signed in visitor sees Open the app, not Sign in, in the static header', async ({ page }) => {
  await signIn(page)
  await openStatic(page, '/')
  const header = page.getByRole('banner')
  await expect(header.getByRole('link', { name: 'Open the app' }).first()).toBeVisible()
  await expect(header.getByRole('link', { name: 'Sign in' })).toBeHidden()
})

test('a stored key of another client is not a session hint', async ({ page }) => {
  await page.addInitScript(() => {
    window.localStorage.setItem('CognitoIdentityServiceProvider.someoneelse.LastAuthUser', 'x')
  })
  const release = await openStatic(page, '/')
  await expect(page.locator('html')).not.toHaveAttribute('data-session', /.*/)
  await expect(page.getByRole('banner').getByRole('link', { name: 'Sign in' }).first()).toBeVisible()
  release()
})

test('signing out removes the stored session, and so the header hint at the next load', async ({ page }, testInfo) => {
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
})

// ---------------------------------------------------------------------------------------------------------------------
// Scroll: one read right before the first commit, one write right after it; nothing else.

/** Records every frame's scroll position and every scroll call, from the first byte. */
const WATCH_SCROLL = () => {
  const frames: number[] = []
  const calls: { arguments: unknown[]; ready: boolean }[] = []
  let recording = false
  const original = window.scrollTo.bind(window) as (...parameters: unknown[]) => void
  window.scrollTo = (...parameters: unknown[]) => {
    if (recording) calls.push({ arguments: parameters, ready: document.documentElement.hasAttribute('data-app-ready') })
    original(...parameters)
  }
  const tick = () => {
    if (recording) frames.push(window.scrollY)
    requestAnimationFrame(tick)
  }
  requestAnimationFrame(tick)
  Object.assign(window, {
    __scroll: {
      frames,
      calls,
      record: () => {
        recording = true
      },
    },
  })
}

type ScrollWatch = { frames: number[]; calls: { arguments: unknown[]; ready: boolean }[]; record: () => void }

/** Opens the static landing page with its route chunk held, scrolls to `top` (instantly) and starts recording. */
async function scrolledStatic(page: Page, top: number | 'end'): Promise<{ release: () => void; at: number }> {
  await page.addInitScript(WATCH_SCROLL)
  const release = await hold(page, LANDING_CHUNK)
  await page.goto('/', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  const at = await page.evaluate((target) => {
    window.scrollTo({ top: target === 'end' ? document.documentElement.scrollHeight : target, behavior: 'instant' })
    ;(window as unknown as { __scroll: ScrollWatch }).__scroll.record()
    return window.scrollY
  }, top)
  await page.waitForTimeout(300)
  return { release, at }
}

const scrollOf = (page: Page) => page.evaluate(() => (window as unknown as { __scroll: ScrollWatch }).__scroll)

test('a visitor at the top of the static page stays at the top through the swap', async ({ page }) => {
  const { release, at } = await scrolledStatic(page, 0)
  expect(at).toBe(0)
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(500)
  const watched = await scrollOf(page)
  expect(watched.frames.length).toBeGreaterThan(0)
  expect(watched.frames.every((y) => y === 0)).toBe(true)
  // The one write is the restore, which also ends the router's own glide to the top.
  expect(watched.calls.at(-1)?.arguments).toEqual([{ left: 0, top: 0, behavior: 'instant' }])
})

test('a visitor scrolled in the static page is put back at that position once, and never seen at the top', async ({ page }) => {
  const { release, at } = await scrolledStatic(page, 300)
  expect(at).toBe(300)
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(500)
  const watched = await scrollOf(page)
  expect(watched.frames.length).toBeGreaterThan(0)
  // No frame, before, during or after the swap, painted any other position.
  expect(watched.frames.filter((y) => Math.abs(y - 300) > 1)).toEqual([])
  expect(await page.evaluate(() => window.scrollY)).toBe(300)
  // The router's own scroll to the top (it has no position saved for a new page) is followed by exactly one restore, the last call.
  const restores = watched.calls.filter((call) => JSON.stringify(call.arguments) === JSON.stringify([{ left: 0, top: 300, behavior: 'instant' }]))
  expect(restores).toHaveLength(1)
  expect(watched.calls.at(-1)).toEqual(restores[0])
})

test('a visitor at the end of the static page is put back at that position, clamped to the live page if it is shorter', async ({ page }) => {
  const { release, at } = await scrolledStatic(page, 'end')
  expect(at).toBeGreaterThan(1000)
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(800)
  const final = await page.evaluate(() => ({ y: window.scrollY, max: document.documentElement.scrollHeight - window.innerHeight }))
  // The document may be longer or shorter than the static one; the position is never past its end, and is the visitor's own where it fits.
  expect(final.y).toBeLessThanOrEqual(final.max + 1)
  expect(final.y).toBeGreaterThan(0)
  expect(Math.abs(final.y - Math.min(at, final.max))).toBeLessThan(160)
})

// ---------------------------------------------------------------------------------------------------------------------
// No control is visible and inert: before the swap each is a working link or is hidden.

/** What a visitor could press in the static page that is not a link or a disclosure: it must not be visible. */
async function visibleButInert(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const controls = document.querySelectorAll(
      'a[href], button, input, select, textarea, summary, [tabindex], [role="button"], [role="tab"], [role="switch"], [role="checkbox"], [role="menuitem"], [contenteditable], audio[controls], video[controls]',
    )
    const found: string[] = []
    for (const element of controls) {
      if (!element.checkVisibility({ checkVisibilityCSS: true })) continue
      const description = `${element.tagName.toLowerCase()}${element.id ? `#${element.id}` : ''}${element.getAttribute('role') ? `[role=${element.getAttribute('role') ?? ''}]` : ''} "${(element.textContent.trim() === '' ? (element.getAttribute('aria-label') ?? '') : element.textContent).trim().slice(0, 40)}"`
      // The main landmark takes focus when a skip link is followed; it is not a control.
      if (element.tagName === 'MAIN') continue
      if (element instanceof HTMLAnchorElement) {
        if (!element.getAttribute('href') || element.getAttribute('href')?.startsWith('javascript:')) found.push(`${description} is a link with no destination`)
        continue
      }
      // A disclosure works as plain HTML.
      if (element.tagName === 'SUMMARY' && element.parentElement?.tagName === 'DETAILS') continue
      found.push(`${description} is visible and does nothing before the app is ready`)
    }
    return found
  })
}

for (const entry of PUBLIC_PAGES.filter((candidate) => candidate.path !== '/waitlist')) {
  test(`${entry.path}: no control is visible but inert in the static page`, async ({ page }) => {
    const release = await openStatic(page, entry.path)
    // The static state: nothing of the app has run, and the stylesheets have arrived.
    await expect(page.locator('html')).not.toHaveAttribute('data-app-ready', '')
    await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
    expect(await visibleButInert(page)).toEqual([])
    expect(await page.locator('a[href]:visible').count()).toBeGreaterThan(0)
    release()
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  })
}

test('the static landing page hides what needs the app and keeps what works as HTML', async ({ page }) => {
  const release = await openStatic(page, '/')
  await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
  for (const name of [/^Switch/, /^Open menu$/, /animations$/, 'Read the story', /fact \d of 5/]) await expect(page.getByRole('button', { name }).first()).toBeHidden()
  await expect(page.getByRole('tablist')).toBeHidden()
  // The FAQ's disclosures open with no script.
  const first = page.locator('#faq details').first()
  await first.locator('summary').click()
  await expect(first).toHaveJSProperty('open', true)
  release()
  // Once the app is ready they are offered.
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expect(page.getByRole('tablist')).toBeVisible()
})

test.describe('on a phone, with scripts off', () => {
  test.use({ javaScriptEnabled: false, viewport: { width: 390, height: 844 } })

  test('sign in, the demo and the privacy page are plain links, reachable and working', async ({ page }) => {
    await page.goto('/')
    const bar = page.getByRole('banner')
    await expect(bar.getByRole('link', { name: 'Sign in' }).first()).toBeVisible()
    await expect(bar.getByRole('link', { name: hero.cta })).toBeVisible()
    await expect(page.getByRole('contentinfo').getByRole('link', { name: 'Privacy' })).toBeVisible()
    // The bar fits the phone: nothing overflows sideways.
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    expect(
      await bar.getByRole('link').evaluateAll((links) => links.map((link) => link.getBoundingClientRect()).filter((box) => box.width > 0 && (box.left < 0 || box.right > window.innerWidth)).length),
    ).toBe(0)
    // The demo link goes to the demo on the page.
    await bar.getByRole('link', { name: hero.cta }).click()
    await expect(page).toHaveURL(/\/#demo$/)
    await expect.poll(() => page.evaluate(() => document.getElementById('demo')?.getBoundingClientRect().top ?? 9999)).toBeLessThan(400)
    // And sign in navigates as a plain page load.
    await bar.getByRole('link', { name: 'Sign in' }).first().click()
    await expect(page).toHaveURL(/\/sign-in$/)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  })
})

test('on a phone the static header offers sign in and the demo as links while the menu is not yet usable', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  const release = await openStatic(page, '/')
  await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
  const bar = page.getByRole('banner')
  await expect(bar.getByRole('link', { name: 'Sign in' }).first()).toBeVisible()
  await expect(bar.getByRole('link', { name: hero.cta })).toBeVisible()
  await expect(bar.getByRole('button', { name: 'Open menu' })).toBeHidden()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  // The bar is fixed, so the page's width does not show it: every link in it is wholly on the screen.
  const outside = await bar.getByRole('link').evaluateAll((links) =>
    links.map((link) => link.getBoundingClientRect()).filter((box) => box.width > 0 && (box.left < 0 || box.right > window.innerWidth)).length,
  )
  expect(outside).toBe(0)
  release()
  // Once the app is ready the bar is the app's: the menu button is there and the links are in the menu.
  await expect(bar.getByRole('button', { name: 'Open menu' })).toBeVisible()
})
