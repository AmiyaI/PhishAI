// What a visitor sees when the API and the site disagree, or a page cannot render: the
// deploy applies the API before it publishes the site, and a rollback does the same with
// the older version, so for a while a page can talk to an API of another version
// (docs/architecture.md, Deploys). The page must degrade to its "try again" state or a
// branded error page, never a blank page or React Router's default error screen.
import { expect, test } from '@playwright/test'
import { demoScenarios } from '../src/test/fixtures.ts'
import { E2E_API_URL } from './env.ts'
import { expectAccessible, json, mockApi, signIn } from './support.ts'

test('scenarios from an older API without their organization show the try again state', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await mockApi(page)
  let older = true
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=email`, (route) =>
    json(route, { scenarios: demoScenarios('email').map((scenario) => (older ? { ...scenario, organization: undefined } : scenario)) }),
  )
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await expect(demo.getByRole('alert')).toHaveText(/PhishAI is being updated right now\. Try again in a moment\./)
  // The rest of the page is unaffected.
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expectAccessible(page)

  older = false
  await demo.getByRole('button', { name: 'Try again' }).click()
  await expect(demo.getByRole('article', { name: /^Email:/ })).toBeVisible()
  expect(errors).toEqual([])
})

test('a page that cannot load shows a branded error page inside the site, with a way back', async ({ page }) => {
  await signIn(page)
  await mockApi(page)
  // After a deploy, an open tab may ask for a chunk the new release no longer has.
  await page.route(/\/assets\/HomePage-[\w-]+\.js$/, (route) => route.abort('failed'))
  await page.goto('/app')
  const main = page.getByRole('main')
  await expect(main.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeVisible()
  await expect(page).toHaveTitle('Something went wrong · PhishAI')
  await expect(page.getByText('Unexpected Application Error')).toHaveCount(0)
  await expect(main.getByRole('button', { name: 'Reload the page' })).toBeVisible()
  await expect(main.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  await expectAccessible(page)

  await page.unroute(/\/assets\/HomePage-[\w-]+\.js$/)
  await main.getByRole('button', { name: 'Reload the page' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
})

test('a signed in layout that cannot load shows the standalone recovery page, and reloading with it back opens the app (Codex’s review of #38)', async ({ page }) => {
  await signIn(page)
  await mockApi(page)
  // The signed in layout is its own chunk (routes.tsx): after a deploy, or offline, its download can fail on a first visit.
  const layout = /\/assets\/AppLayout-[\w-]+\.js$/
  await page.route(layout, (route) => route.abort('failed'))
  await page.goto('/app')
  const main = page.getByRole('main')
  await expect(main.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeVisible()
  await expect(page).toHaveTitle('Something went wrong · PhishAI')
  // Standalone: the layout that failed draws nothing, and React Router's own error screen never shows.
  await expect(page.getByRole('main')).toHaveCount(1)
  await expect(page.getByRole('banner')).toHaveCount(0)
  await expect(page.getByText('Unexpected Application Error')).toHaveCount(0)
  await expect(main.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  await expectAccessible(page)

  await page.unroute(layout)
  await main.getByRole('button', { name: 'Reload the page' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
  await expect(page.getByRole('banner')).toBeVisible()
})

test('a first visit shows the page shaped placeholder while the signed in layout downloads, and the layout arrives with its page where the placeholder was, moving nothing (Codex’s review of #38)', async ({ page }) => {
  await signIn(page)
  await mockApi(page)
  // Every shift the browser scores (Cumulative Layout Shift) from the first paint on, with what moved.
  await page.addInitScript(() => {
    const shifts: { value: number; moved: string[] }[] = []
    Object.assign(window, { layoutShifts: shifts })
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; sources: { node: Node | null }[] })[]) {
        shifts.push({ value: entry.value, moved: entry.sources.map((source) => source.node?.nodeName ?? '') })
      }
    }).observe({ type: 'layout-shift', buffered: true })
  })
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(/\/assets\/AppLayout-[\w-]+\.js$/, async (route) => {
    await held
    await route.continue()
  })
  await page.goto('/app/round')
  const placeholder = page.getByRole('status', { name: 'Loading' })
  await expect(placeholder).toBeVisible()
  await expect(page.getByRole('banner')).toHaveCount(0)
  const waiting = await placeholder.boundingBox()
  // The site's font is fetched when text first needs it, and the placeholder has none, so on a first visit the header's
  // words swap into it just after they appear (font-display: swap; CI's Linux browser shows its nav move by 0.0003 for it),
  // whether or not the layout came late. Loaded first, so what this measures is the layout's arrival alone.
  await page.evaluate(() => document.fonts.load('1rem "Geist Variable"'))
  release()
  const heading = page.getByRole('heading', { level: 1, name: 'No round in progress' })
  await expect(heading).toBeVisible()
  await expect(page.getByRole('banner')).toBeVisible()
  await expect(placeholder).toHaveCount(0)
  // The page's column is where the placeholder's was: the same left edge, top and width.
  const main = await page.locator('main').boundingBox()
  expect({ x: main?.x, y: main?.y, width: main?.width }).toEqual({ x: waiting?.x, y: waiting?.y, width: waiting?.width })
  // The page arrived on its own (no press): its heading takes focus, as on any first load of the round.
  await expect(heading).toBeFocused()
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  // Nothing the layout draws moved, nor the page around it. (The page's own content settling below its heading, its footer pushed down as the round's panel replaces its skeleton, is the page's, on any visit.)
  const shifts = await page.evaluate(() => (window as unknown as { layoutShifts: { value: number; moved: string[] }[] }).layoutShifts)
  expect(shifts.filter((shift) => shift.moved.some((name) => ['HTML', 'BODY', 'HEADER', 'MAIN', 'NAV'].includes(name)))).toEqual([])
})
