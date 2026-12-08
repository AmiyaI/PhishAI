// The pause controls are offered once the app's root has committed and its handlers are live, on every way the app can start
// (src/app/AppReady.tsx): the public pages, the signed in app, a failed chunk, a chunk that is late.
import { expect, test, type Page, type Route } from '@playwright/test'
import { CHUNK_RELOAD_KEY } from '../src/app/chunkReload.ts'
import { mockApi, signIn } from './support.ts'

const BELOW_THE_FOLD = /\/assets\/BelowTheFold-[\w-]+\.js$/
const LANDING_CHUNK = /\/assets\/LandingPage-[\w-]+\.js$/

/** Every pause control on the page is shown, and one of them works. */
async function expectPauseControlsWork(page: Page) {
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  const controls = page.locator('.motion-toggle')
  await expect.poll(async () => controls.count()).toBeGreaterThan(0)
  for (const control of await controls.all()) await expect(control).toBeVisible()
  // The footer's is the one a pointer reaches (the other is the keyboard's, shown on focus).
  const footer = page.getByRole('contentinfo').locator('.motion-toggle')
  await expect(footer).toHaveText(/Pause animations/)
  await footer.click()
  await expect(page.locator('html')).toHaveAttribute('data-motion', 'still')
  await expect(footer).toHaveText(/Play animations/)
}

test.beforeEach(async ({ page }) => {
  await mockApi(page, { staticPage: true })
  // Full motion: under reduced motion the control is not offered at all.
  await page.emulateMedia({ reducedMotion: 'no-preference' })
})

test('a static page replaced by the app offers the pause control', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expectPauseControlsWork(page)
})

test('a page whose route state a redirect left offers the pause control', async ({ page }) => {
  await page.goto('/privacy')
  await page.evaluate(() => {
    window.history.replaceState({ usr: {}, key: 'k', idx: 0 }, '')
  })
  await page.reload()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expectPauseControlsWork(page)
})

test('the signed in app, started directly, offers the pause controls', async ({ page }) => {
  await signIn(page)
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expectPauseControlsWork(page)
})

test('opening the app while the landing sections are still late offers the pause controls', async ({ page }) => {
  test.setTimeout(60_000)
  await signIn(page)
  await page.route(BELOW_THE_FOLD, async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, 9000))
    await route.fallback()
  })
  await page.goto('/')
  // The static page stays until the sections have arrived (9 seconds here); then the app starts, and the visitor opens the app.
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible({ timeout: 15_000 })
  await page.getByRole('banner').getByRole('link', { name: 'Open the app' }).first().or(page.getByRole('button', { name: 'Open menu' })).first().click()
  const menu = page.getByRole('dialog', { name: 'Menu' })
  if (await menu.isVisible()) await menu.getByRole('link', { name: 'Open the app' }).click()
  await expect(page).toHaveURL(/\/app$/)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expectPauseControlsWork(page)
})

test('a landing chunk that failed leaves the recovery screen with the app ready', async ({ page }) => {
  await page.addInitScript((key) => {
    window.sessionStorage.setItem(key, '1')
  }, CHUNK_RELOAD_KEY)
  await page.route(LANDING_CHUNK, (route: Route) => route.abort('failed'))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
})

test('a visitor who navigates right after the late sections arrive has the pause control', async ({ page }) => {
  test.setTimeout(60_000)
  await page.route(BELOW_THE_FOLD, async (route: Route) => {
    await new Promise((resolve) => setTimeout(resolve, 9000))
    await route.fallback()
  })
  await page.goto('/')
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible({ timeout: 15_000 })
  await page.getByRole('contentinfo').getByRole('link', { name: 'Privacy' }).click()
  await expect(page).toHaveURL(/\/privacy$/)
  await expectPauseControlsWork(page)
})
