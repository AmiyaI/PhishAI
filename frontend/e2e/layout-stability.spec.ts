// The page the build wrote and the page the app replaces it with have the same layout: every heading stays where it was when the app
// takes over, with one stated tolerance (the demo may end up shorter than the room its skeleton reserved, and what follows the demo
// moves with it). A visitor reading the static page must not have the content shift under them (docs/discoverability.md).
import { expect, test, type Page, type Route } from '@playwright/test'
import { mockApi } from './support.ts'

const MAIN_BUNDLE = /\/assets\/index-[\w-]+\.js$/

/** Every public page the build prerenders in the open mode build. */
const PAGES = ['/', '/privacy', '/terms', '/sign-in', '/sign-up', '/confirm', '/forgot-password']

type Heading = { id: string; top: number }

/** The document height, the demo's, and where every heading is, by its tag, full text and occurrence (identity, not position in the list). */
async function layoutOf(page: Page) {
  return page.evaluate(() => {
    const seen = new Map<string, number>()
    const headings = [...document.querySelectorAll('h1, h2, h3, h4')]
      .filter((element) => element.getClientRects().length > 0)
      .map((element) => {
        // Where the layout puts it, not where an entrance transform has it for now: the sum of the offsets up the tree.
        let top = 0
        for (let node: HTMLElement | null = element as HTMLElement; node; node = node.offsetParent as HTMLElement | null) top += node.offsetTop
        const key = `${element.tagName} ${element.textContent.trim()}`
        const occurrence = (seen.get(key) ?? 0) + 1
        seen.set(key, occurrence)
        return { id: `${key} #${String(occurrence)}`, top }
      })
    const demo = document.getElementById('demo')
    return { height: document.documentElement.scrollHeight, demo: demo ? demo.offsetHeight : 0, demoBottom: demo ? demo.offsetTop + demo.offsetHeight : 0, headings }
  })
}

/**
 * Loads `path` with the app held back, records the layout, releases the app, waits until it has taken over and (on the landing page)
 * the demo's scenario has arrived, records it again, and asserts that nothing moved: every heading of the build's page is where it was,
 * except what comes after the demo, which moves by exactly the change in the demo's own height. The demo reserves the larger room on the
 * wide screens, so a scenario shorter than it leaves the demo, and what follows it, up to `maxShrink` px shorter; on a phone the reserve is
 * a constant, so a message taller than it grows the demo by up to `maxGrow` px.
 */
async function expectLayoutHolds(page: Page, path: string, maxShrink: number, maxGrow = 2) {
  let release: () => void = () => undefined
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(MAIN_BUNDLE, async (route: Route) => {
    await released
    await route.fallback()
  })
  await page.goto(path, { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  // Styled and with its fonts: what the build's page looks like once it has settled.
  await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
  await page.evaluate(() => document.fonts.ready.then(() => undefined))
  await page.waitForTimeout(500)
  const before = await layoutOf(page)
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  if (path === '/') await expect(page.getByRole('region', { name: 'Phishing or legitimate?' }).getByRole('article')).toBeVisible()
  await page.evaluate(() => document.fonts.ready.then(() => undefined))
  // Nothing is still settling: the layout is read until it has not changed for a moment.
  let after = await layoutOf(page)
  for (let step = 0; step < 20; step++) {
    await page.waitForTimeout(250)
    const next = await layoutOf(page)
    const still = next.height === after.height && next.headings.length === after.headings.length
    after = next
    if (still && step >= 3) break
  }
  const demoChange = after.demo - before.demo
  expect(demoChange, `the demo grew from ${String(before.demo)} to ${String(after.demo)}`).toBeLessThanOrEqual(maxGrow)
  expect(-demoChange, `the demo shrank from ${String(before.demo)} to ${String(after.demo)}`).toBeLessThanOrEqual(maxShrink)
  const moved: string[] = []
  for (const heading of before.headings) {
    const now = after.headings.find((candidate: Heading) => candidate.id === heading.id)
    // Below the demo everything moves with it.
    const expected = heading.top >= before.demoBottom - 1 && before.demo > 0 ? demoChange : 0
    const shift = now ? now.top - heading.top - expected : Number.NaN
    if (!(Math.abs(shift) <= 2)) moved.push(`${heading.id} ${String(heading.top)} -> ${String(now?.top)} (expected ${String(expected)} more)`)
  }
  expect(moved).toEqual([])
  expect(Math.abs(after.height - before.height - demoChange), `document height ${String(before.height)} -> ${String(after.height)}`).toBeLessThanOrEqual(2)
}

for (const reducedMotion of ['no-preference', 'reduce'] as const) {
  for (const path of PAGES) {
    test(`the app takes over ${path} keeping every heading where it was, the demo excepted (${reducedMotion === 'reduce' ? 'reduced motion' : 'full motion'})`, async ({ page }) => {
      await mockApi(page, { demo: 'shipped' })
      await page.emulateMedia({ reducedMotion })
      // The shipped demo's first message is shorter than the room the skeleton holds on some screens (the wide ones above 1366px of height
      // and the tablet widths): the demo then ends up shorter, by at most this.
      await expectLayoutHolds(page, path, 200)
    })
  }
}

/** Widths and heights where the demo's frame is sized differently (phone, the small breakpoint and its edge, a tablet, a short desktop), and a larger text size. */
const SHAPES: { name: string; width: number; height: number; fontSize: string | undefined; maxGrow?: number }[] = [
  { name: '360 wide', width: 360, height: 780, fontSize: undefined, maxGrow: 12 },
  { name: '390 wide', width: 390, height: 844, fontSize: undefined },
  { name: '430 wide', width: 430, height: 932, fontSize: undefined },
  { name: '639 wide', width: 639, height: 900, fontSize: undefined },
  { name: '640 wide', width: 640, height: 900, fontSize: undefined },
  { name: '768 wide', width: 768, height: 1024, fontSize: undefined },
  { name: 'a short desktop', width: 1280, height: 600, fontSize: undefined },
  { name: 'a desktop 1080 high', width: 1920, height: 1080, fontSize: undefined },
  { name: 'text enlarged to 125%', width: 1280, height: 800, fontSize: '125%' },
]
for (const shape of SHAPES) {
  test(`the app takes over the landing page keeping every heading where it was, the demo excepted, at ${shape.name}`, async ({ page }) => {
    await mockApi(page, { demo: 'shipped' })
    await page.setViewportSize({ width: shape.width, height: shape.height })
    if (shape.fontSize) {
      await page.addInitScript((size) => {
        document.documentElement.style.fontSize = size
      }, shape.fontSize)
    }
    // Larger text rewraps the message, so the frame the skeleton reserved can be taller than the message needs; the sections below then end up higher.
    await expectLayoutHolds(page, '/', 260, shape.maxGrow)
  })
}

test('a resize across the stakes breakpoint before the app takes over leaves the static page matching the layout the app chooses (headings stay put, the demo excepted)', async ({ page }) => {
  await mockApi(page, { demo: 'shipped' })
  await page.setViewportSize({ width: 1280, height: 800 })
  let release: () => void = () => undefined
  const released = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(MAIN_BUNDLE, async (route: Route) => {
    await released
    await route.fallback()
  })
  await page.goto('/', { waitUntil: 'commit' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await page.waitForFunction(() => [...document.querySelectorAll('link[rel=stylesheet]')].every((link) => (link as HTMLLinkElement).sheet !== null))
  await expect(page.locator('html')).toHaveAttribute('data-stakes', 'pinned')
  // A rotation to a phone's width while the page is static: the layout follows.
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(page.locator('html')).toHaveAttribute('data-stakes', 'swipe')
  await page.waitForTimeout(500)
  const before = await layoutOf(page)
  release()
  await expect(page.getByRole('button', { name: /^Switch to/ })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' }).getByRole('article')).toBeVisible()
  await page.waitForTimeout(1500)
  const after = await layoutOf(page)
  const demoChange = after.demo - before.demo
  for (const heading of before.headings) {
    const now = after.headings.find((candidate: Heading) => candidate.id === heading.id)
    const expected = heading.top >= before.demoBottom - 1 ? demoChange : 0
    expect(Math.abs((now?.top ?? Number.NaN) - heading.top - expected), `${heading.id} at ${String(heading.top)}`).toBeLessThanOrEqual(2)
  }
})

test('with the main script blocked the page is left as plain HTML would be: transitions and smooth scrolling come back, and the pause control is not offered', async ({ page }) => {
  test.setTimeout(30_000)
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'no-preference' })
  await page.route(MAIN_BUNDLE, (route: Route) => route.abort('failed'))
  await page.goto('/', { waitUntil: 'load' })
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-first-load', '')
  // The pause control does nothing without the app, so it is not offered (it keeps its room).
  await expect(page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' })).toBeHidden()
  // A bounded time later the bootstrap lets go of the first load's rules.
  await expect(page.locator('html')).not.toHaveAttribute('data-first-load', /.*/, { timeout: 12_000 })
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior)).toBe('smooth')
})
