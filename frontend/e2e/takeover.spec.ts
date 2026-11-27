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

test.beforeEach(async ({ page }) => {
  await mockApi(page)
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

test('a document opened by its file name (privacy.html) is the address it is: not a page, one set of tags, not listed', async ({ page }) => {
  await page.goto('/privacy.html')
  await expect(page.getByRole('heading', { level: 1, name: 'This link leads nowhere' })).toBeVisible()
  await expect(page.locator('head title')).toHaveCount(1)
  await expect(page.locator('meta[name="description"]')).toHaveCount(1)
  await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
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

test('a visitor who scrolls the static page before the app starts stays where they are', async ({ page }) => {
  const release = await holdMainBundle(page)
  await page.goto('/privacy', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await page.evaluate(() => {
    window.scrollTo({ top: 700, behavior: 'instant' })
  })
  expect(await page.evaluate(() => Math.round(window.scrollY))).toBeGreaterThan(500)
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await page.waitForTimeout(800)
  expect(await page.evaluate(() => Math.round(window.scrollY))).toBeGreaterThan(500)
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
