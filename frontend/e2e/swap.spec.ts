// How the app replaces the static page the build wrote (src/main.tsx, src/app/preload.ts, src/site/KeepScroll.tsx): the
// static page stays, whole, until everything the first render needs has loaded, however long that takes, and is then
// replaced in one step; the head belongs to the app from then on; the visitor's scroll position is put back once; and
// nothing in the static page looks usable while it needs the app. Rules and reasons: docs/discoverability.md.
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page, type Route } from '@playwright/test'
import { CHUNK_RELOAD_KEY } from '../src/app/chunkReload.ts'
import { faq, hero } from '../src/features/landing/content.ts'
import { stakes } from '../src/features/landing/stakes.ts'
import { PUBLIC_PAGES } from '../src/site/seo/pages.ts'
import { E2E_API_URL } from './env.ts'
import { mockApi, signIn } from './support.ts'

/** The site these tests run against, as vite build wrote it (playwright.config.ts). */
const BUILT_SITE = fileURLToPath(new URL('../.e2e/accounts/', import.meta.url))
const MAIN_BUNDLE = /\/assets\/index-[\w-]+\.js$/
const LANDING_CHUNK = /\/assets\/LandingPage-[\w-]+\.js$/
const BELOW_THE_FOLD = /\/assets\/BelowTheFold-[\w-]+\.js$/
const HERO = hero.headingLines.join(' ')
const stakesHeading = stakes.heading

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
  const calls: { arguments: unknown[]; ready: boolean; max: number; heading: number | null }[] = []
  let recording = false
  // Where in the document the heading a test has named (window.__heading, its text) rests when a scroll is asked for: without its
  // entrance transform, as the page measures it. Null when no heading is named or it is not in the page.
  const watchedHeading = (): number | null => {
    const text = (window as unknown as { __heading?: string }).__heading
    if (text === undefined) return null
    for (const element of document.querySelectorAll('main h1, main h2')) {
      if (element.textContent.trim().replace(/\s+/g, ' ') !== text) continue
      let shift = 0
      for (let node: Element | null = element; node; node = node.parentElement) {
        const match = /^matrix\(([^)]*)\)$/.exec(getComputedStyle(node).transform)
        shift += match ? Number(match[1]?.split(',')[5] ?? 0) : 0
      }
      return element.getBoundingClientRect().top - shift + window.scrollY
    }
    return null
  }
  const original = window.scrollTo.bind(window) as (...parameters: unknown[]) => void
  window.scrollTo = (...parameters: unknown[]) => {
    if (recording) {
      calls.push({
        arguments: parameters,
        ready: document.documentElement.hasAttribute('data-app-ready'),
        max: document.documentElement.scrollHeight - window.innerHeight,
        heading: watchedHeading(),
      })
    }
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

type ScrollWatch = { frames: number[]; calls: { arguments: unknown[]; ready: boolean; max: number; heading: number | null }[]; record: () => void }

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
  // (The hero's heading is the anchor and the live hero is laid out as the static one, so the position is the same to a pixel or two.)
  expect(watched.frames.filter((y) => Math.abs(y - 300) > 1)).toEqual([])
  expect(Math.abs((await page.evaluate(() => window.scrollY)) - 300)).toBeLessThanOrEqual(1)
  // The router's own scroll to the top (it has no position saved for a new page) is followed by exactly one restore, the last call.
  const restores = watched.calls.filter((call) => {
    const [options] = call.arguments as [{ left: number; top: number; behavior: string }]
    return options.behavior === 'instant' && Math.abs(options.top - 300) <= 1
  })
  expect(restores).toHaveLength(1)
  expect(watched.calls.at(-1)).toEqual(restores[0])
})

test('a visitor at the end of the static page is put back under the same heading, or at the end of the live page if that is shorter', async ({ page }) => {
  await holdScenarios(page)
  const { release, at } = await scrolledStatic(page, 'end')
  expect(at).toBeGreaterThan(1000)
  const before = await readingPlace(page)
  expect(before, 'the static page has a heading above the reading line').not.toBeNull()
  // The scroll watcher notes where this heading is in the document at each write.
  await page.evaluate((text) => Object.assign(window, { __heading: text }), (before?.key ?? '').replace(/^H\d:/, '').replace(/#\d+$/, ''))
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(800)
  const final = await page.evaluate(() => ({ y: window.scrollY, max: document.documentElement.scrollHeight - window.innerHeight }))
  // The position is never past the end of the live document.
  expect(final.y).toBeLessThanOrEqual(final.max + 1)
  expect(final.y).toBeGreaterThan(0)
  const after = await readingPlace(page)
  // Under the same heading as before: the live page is taller, so the number alone would not be.
  expect(after?.key).toBe(before?.key)
  // The restore itself: the last instant write, and the end of the document at that moment.
  const restore = (await scrollOf(page)).calls.filter((call) => (call.arguments[0] as { behavior?: string } | undefined)?.behavior === 'instant').at(-1)
  expect(restore, 'the position was restored').toBeDefined()
  const written = (restore?.arguments[0] as { top: number }).top
  // What the restore should have been, worked out here from where the heading was in the live document at that moment: the
  // position that puts it at the distance it had, or the end of the document where that is past it. A wrong write cannot excuse itself.
  expect(restore?.heading, 'the heading was in the live page at the restore').not.toBeNull()
  const asked = (restore?.heading ?? 0) - (before?.top ?? 0)
  // At, or past, the end of the live document as it was at the restore.
  const short = asked >= (restore?.max ?? Infinity) - 1
  const detail = JSON.stringify({ before, after, final, written, asked, max: restore?.max })
  // The page writes the position itself and the browser clamps it to the document.
  expect(Math.abs(written - asked), detail).toBeLessThan(wideLimit(page))
  const exact = Math.abs((after?.top ?? 9999) - (before?.top ?? 0)) < wideLimit(page)
  // Once the page has rested: the same heading at the same distance from the top of the screen as before. Otherwise only where the
  // position asked for was the end of the live document, or past it, and the visitor is at the very end of the document now (it
  // grows as it loads and the browser keeps them at its end; docs/discoverability.md). Anywhere else is a wrong position.
  if (!exact) {
    expect(short, detail).toBe(true)
    expect(final.y, detail).toBeGreaterThanOrEqual(final.max - 1)
  }
})

/** How far the heading the visitor is under may be from where it was: a few pixels on a phone; on a wide screen the pinned "why this matters" stage measures itself after the first commit and grows by about 50 px. */
const wideLimit = (page: Page) => ((page.viewportSize()?.width ?? 0) >= 1024 ? 60 : 8)

/** The demo's scenarios arrive from the network a moment after the swap and grow the demo (about 250 px): that is loading, not the swap, so it is held back to see what the swap itself does. */
const holdScenarios = (page: Page) =>
  page.route(`${E2E_API_URL}/v1/demo/scenarios**`, async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, 6000))
    await route.fallback()
  })

/** The heading a visitor is under, as KeepScroll chooses it (src/site/scrollAnchor.ts), and where it sits, without its entrance transform. */
const readingPlace = (page: Page) =>
  page.evaluate(() => {
    const shift = (element: Element) => {
      let total = 0
      for (let node: Element | null = element; node; node = node.parentElement) {
        const match = /^matrix\(([^)]*)\)$/.exec(getComputedStyle(node).transform)
        total += match ? Number(match[1]?.split(',')[5] ?? 0) : 0
      }
      return total
    }
    const seen = new Map<string, number>()
    let found: { key: string; top: number } | null = null
    for (const element of document.querySelectorAll('main h1, main h2')) {
      const box = element.getBoundingClientRect()
      if (box.height === 0 || box.width === 0) continue
      const base = `${element.tagName}:${element.textContent.trim().replace(/\s+/g, ' ')}`
      const nth = seen.get(base) ?? 0
      seen.set(base, nth + 1)
      const top = box.top - shift(element)
      if (top <= window.innerHeight / 3) found = { key: `${base}#${String(nth)}`, top }
    }
    return found
  })

// Two positions per screen size: wide screens (4000 and 7000 px, where the live page's pinned stakes layout makes it about 2,200 px taller)
// and narrow ones (3000 and 6000 px).
for (const [index, name] of ['the first', 'the second'].entries()) {
  test(`a visitor scrolled to ${name} of two positions in the static page stays under the same heading after the swap`, async ({ page }) => {
    const wide = (page.viewportSize()?.width ?? 0) >= 1024
    const position = (wide ? [4000, 7000] : [3000, 6000])[index] ?? 0
    await holdScenarios(page)
    const { release } = await scrolledStatic(page, position)
    const before = await readingPlace(page)
    expect(before, 'the static page has a heading above the reading line').not.toBeNull()
    release()
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    // The sections settle (their entrance transitions end), then the same heading is where it was.
    await page.waitForTimeout(1500)
    const after = await readingPlace(page)
    expect(JSON.stringify(after), 'after').toContain(before?.key ?? '')
    // Within a few pixels on a phone. On a wide screen the pinned "why this matters" stage measures itself after the first commit and
    // grows by about 50 px, which moves what is below it by that much (docs/discoverability.md): the page was about 2,200 px off before.
    expect(Math.abs((after?.top ?? 9999) - (before?.top ?? 0)), `${JSON.stringify(before)} then ${JSON.stringify(after)}`).toBeLessThan(wideLimit(page))
  })
}

/** Where the section with this id is relative to the top of the screen, or null. */
const sectionTop = (page: Page, id: string) => page.evaluate((target) => document.getElementById(target)?.getBoundingClientRect().top ?? null, id)

test('a visitor who scrolls the static page opened at a section address is not taken back to that section by the swap', async ({ page }) => {
  await holdScenarios(page)
  const release = await hold(page, LANDING_CHUNK)
  await page.goto('/#faq', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  // The browser has taken the static page to the section; the visitor then reads elsewhere, with the wheel, before the app has loaded.
  await expect.poll(() => sectionTop(page, 'faq')).toBeLessThan(200)
  await page.mouse.move(200, 300)
  // The wheel is applied by the browser in its own time, and on a loaded machine one sent while the browser is still settling on
  // the fragment moves nothing: the visitor wheels until they have left the FAQ, then the page rests.
  await expect(async () => {
    await page.mouse.wheel(0, -1500)
    await expect.poll(() => sectionTop(page, 'faq'), { message: 'the visitor has left the FAQ', timeout: 1500 }).toBeGreaterThan(400)
  }).toPass({ timeout: 15_000 })
  await page.waitForTimeout(800)
  const before = await readingPlace(page)
  expect(before, 'the static page has a heading above the reading line').not.toBeNull()
  expect(await sectionTop(page, 'faq'), 'the visitor has left the FAQ').toBeGreaterThan(400)
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  // Longer than the page holds a fragment (about 5 seconds at most, 0.8 s once the layout is still).
  await page.waitForTimeout(2500)
  const after = await readingPlace(page)
  expect(after?.key, 'the same heading').toBe(before?.key)
  expect(Math.abs((after?.top ?? 9999) - (before?.top ?? 0)), `${JSON.stringify(before)} then ${JSON.stringify(after)}`).toBeLessThan(wideLimit(page))
  expect(await sectionTop(page, 'faq'), 'not taken back to the FAQ').toBeGreaterThan(400)
})

test('a visitor who does not scroll the static page opened at a section address ends at that section', async ({ page }) => {
  await holdScenarios(page)
  const release = await hold(page, LANDING_CHUNK)
  await page.goto('/#faq', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  await expect.poll(() => sectionTop(page, 'faq')).toBeLessThan(200)
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  // The live page is laid out differently above the section, so it is the fragment, not the old number, that decides where this ends.
  await expect.poll(() => sectionTop(page, 'faq'), { timeout: 10_000 }).toBeLessThan(200)
  await page.waitForTimeout(1500)
  const top = await sectionTop(page, 'faq')
  expect(top).toBeGreaterThanOrEqual(0)
  expect(top).toBeLessThan(200)
})

test('a visitor inside the pinned "why this matters" section stays at the same distance below its heading after the swap', async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) < 1024, 'the section is pinned on wide screens only')
  await holdScenarios(page)
  const release = await hold(page, LANDING_CHUNK)
  await page.goto('/', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  const stakes = page.getByRole('heading', { level: 2, name: stakesHeading })
  // About 800 px below the heading, inside the section, in the static page.
  await stakes.evaluate((heading) => {
    window.scrollTo({ top: heading.getBoundingClientRect().top + window.scrollY + 800, behavior: 'instant' })
  })
  await page.waitForTimeout(300)
  const sectionOf = () => stakes.evaluate((heading) => heading.closest('section')?.getBoundingClientRect().top ?? null)
  const before = await sectionOf()
  release()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(1500)
  const after = await sectionOf()
  // Under the pinned layout the heading stays on the screen while the visitor reads on, so the section's own top is what keeps the place.
  expect(Math.abs((after ?? 9999) - (before ?? 0)), `${String(before)} then ${String(after)}`).toBeLessThan(wideLimit(page))
})

test('a page opened by its address starts at its top, whatever the page before it in the tab was scrolled to', async ({ page }) => {
  // Found on the dev site: Terms scrolled down, then Privacy opened by its address, opened part way down.
  await page.goto('/terms')
  await page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
  })
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(300)
  // Long enough for the position to be noted, as a visitor who read the page would leave it.
  await page.waitForTimeout(300)
  await page.goto('/privacy')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(800)
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeInViewport()
})

test('a reload of a page a visitor scrolled keeps their place', async ({ page }) => {
  await page.goto('/privacy')
  await page.evaluate(() => {
    window.scrollTo({ top: 1500, behavior: 'instant' })
  })
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(1000)
  const before = await readingPlace(page)
  await page.waitForTimeout(300)
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(800)
  const after = await readingPlace(page)
  expect(after?.key).toBe(before?.key)
  expect(Math.abs((after?.top ?? 9999) - (before?.top ?? 0))).toBeLessThan(wideLimit(page))
})

test('a reload of a signed in page a learner scrolled keeps their place: nothing but the app draws it', async ({ page }) => {
  await signIn(page)
  await page.goto('/app/progress')
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Achievements' })).toBeVisible()
  const top = await page.evaluate(() => {
    const most = document.documentElement.scrollHeight - window.innerHeight
    window.scrollTo({ top: Math.min(900, most), behavior: 'instant' })
    return window.scrollY
  })
  expect(top).toBeGreaterThan(300)
  await page.waitForTimeout(300)
  await page.reload()
  await expect(page.getByRole('region', { name: 'Achievements' })).toBeVisible()
  await expect.poll(() => page.evaluate(() => window.scrollY), { timeout: 5000 }).toBeGreaterThan(top - 60)
  expect(Math.abs((await page.evaluate(() => window.scrollY)) - top)).toBeLessThan(60)
})

test('going back to a page from another document finds the place it was left at, and the page between started at its top', async ({ page }) => {
  await page.goto('/terms')
  await page.evaluate(() => {
    window.scrollTo({ top: 700, behavior: 'instant' })
  })
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(600)
  const before = await readingPlace(page)
  await page.waitForTimeout(300)
  await page.goto('/privacy')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(500)
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
  await page.goBack()
  await expect(page.getByRole('heading', { level: 1, name: 'Terms' })).toBeAttached()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.waitForTimeout(800)
  const after = await readingPlace(page)
  expect(after?.key).toBe(before?.key)
  expect(Math.abs((after?.top ?? 9999) - (before?.top ?? 0))).toBeLessThan(wideLimit(page))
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

// ---------------------------------------------------------------------------------------------------------------------
// The forms: in the static page a form is hidden whole (no label without its field) and one line says it is on its way.

for (const path of ['/sign-in', '/sign-up', '/confirm', '/forgot-password']) {
  test(`${path}: the static page has no label without its field, and no empty card`, async ({ page }) => {
    const release = await openStatic(page, path)
    await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
    const card = page.locator('.auth-card')
    await expect(card).toBeVisible()
    await expect(card.getByText('Loading the form…')).toBeVisible()
    expect(await page.locator('label:visible').count()).toBe(0)
    expect(await card.evaluate((element) => element.getBoundingClientRect().height)).toBeGreaterThan(40)
    // The way to the other page still works.
    await expect(page.getByRole('main').getByRole('link').first()).toBeVisible()
    release()
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    await expect(card.getByText('Loading the form…')).toHaveCount(0)
    await expect(page.locator('label:visible').first()).toBeVisible()
  })
}

test.describe('the forms with scripts off', () => {
  test.use({ javaScriptEnabled: false })

  test('say that they need JavaScript, and do not promise to load', async ({ page }) => {
    await page.goto('/sign-in')
    const card = page.locator('.auth-card')
    await expect(card.getByText('This form needs JavaScript')).toBeVisible()
    await expect(card.getByText('Loading the form…')).toBeHidden()
    expect(await page.locator('label:visible').count()).toBe(0)
  })
})
