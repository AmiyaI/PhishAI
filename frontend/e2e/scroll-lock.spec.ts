// The shared scroll lock (src/components/scrollLock.ts) in a real browser with a classic scrollbar,
// which takes room from the page, as Windows and Linux show one by default: the badge detail holds
// the page still without moving anything sideways, and closing leaves the page where it was.
import { expect, test, type Locator, type Page } from '@playwright/test'
import type { FakeLearner } from './learner.ts'
import { learner, mockApi, signIn } from './support.ts'

// Headless Chromium hides scrollbars unless told not to; the page then takes one from a stylesheet (below).
test.use({ launchOptions: { ignoreDefaultArgs: ['--hide-scrollbars'] } })

const EARNED = ['first_catch', 'no_overreach', 'domain_eye', 'comeback', 'reporter', 'steady'] as const
let fake: FakeLearner

test.beforeEach(async ({ page }) => {
  await signIn(page)
  fake = await mockApi(page, { learner: learner({ earned: [...EARNED] }) })
})

async function openShelf(page: Page): Promise<Locator> {
  await page.goto('/app/progress')
  const shelf = page.getByRole('region', { name: 'Achievements' })
  await expect(shelf.getByRole('heading', { level: 3, name: 'Earned' })).toBeVisible()
  return shelf
}

test('the detail keeps the page’s width and its place: a classic scrollbar’s room is kept, and closing leaves the page where it was (Codex’s verification of #33)', async ({ page }, testInfo) => {
  const shelf = await openShelf(page)
  // A classic scrollbar that takes room from the page, as on Windows or Linux by default.
  await page.addStyleTag({ content: '::-webkit-scrollbar { width: 15px; } ::-webkit-scrollbar-thumb { background-color: gray; }' })
  const bar = await page.evaluate(() => window.innerWidth - document.documentElement.clientWidth)
  if (!testInfo.project.name.startsWith('phone')) expect(bar).toBeGreaterThan(0)
  // Near the foot of the page, where a page that grew shorter would clamp the position.
  await page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
  })
  const heading = shelf.getByRole('heading', { level: 3, name: 'Earned' })
  // What the learner sees move: the main column's width and place (which a lost scrollbar would widen and shift), the
  // fixed header's centred bar (fixed to the viewport, so outside the body's padding), and the scroll position.
  const measure = () =>
    page.evaluate(() => {
      const main = document.querySelector('main')?.getBoundingClientRect()
      const bar = document.querySelector('header > *')?.getBoundingClientRect()
      return { left: main?.left, width: main?.width, headerLeft: bar?.left, headerWidth: bar?.width, y: window.scrollY }
    })
  const before = await measure()
  const headingBefore = await heading.boundingBox()
  const row = shelf.getByRole('button', { name: 'Week' })
  await row.click()
  const dialog = page.getByRole('dialog', { name: 'Week' })
  await expect(dialog).toBeVisible()
  // Held: the same width, so nothing moves sideways, and the same place (a browser may settle its scrollbar a frame late).
  await expect.poll(measure).toEqual(before)
  expect((await heading.boundingBox())?.x).toBe(headingBefore?.x)
  await dialog.getByRole('button', { name: 'Close' }).click()
  await expect(dialog).toBeHidden()
  await expect(row).toBeFocused()
  expect(await measure()).toEqual(before)
})

test('closing a detail whose achievement was earned while it was open shows the trophy that takes focus: the page is put back first, then focus is placed (Codex’s review of #38)', async ({ page }) => {
  // The clock is the page's own, so the shelf's data can go stale on demand; time still flows.
  await page.clock.install()
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const shelf = await openShelf(page)
  await page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
  })
  const row = shelf.getByRole('button', { name: 'Week' })
  await row.click()
  const dialog = page.getByRole('dialog', { name: 'Week' })
  await expect(dialog).toHaveAccessibleDescription(/Not earned yet$/)
  // Earned meanwhile: the data goes stale and the connection comes back, so the shelf reads it again while the detail is open.
  fake.earned.add('week')
  await page.clock.fastForward(31_000)
  await page.context().setOffline(true)
  await page.context().setOffline(false)
  await expect(dialog).toHaveAccessibleDescription(/Earned$/)
  await dialog.getByRole('button', { name: 'Close' }).click()
  await expect(dialog).toBeHidden()
  const trophy = shelf.getByRole('list', { name: 'Earned' }).getByRole('button', { name: 'Week' })
  await expect(trophy).toBeFocused()
  // Focus is where the learner can see it, and stays there: nothing scrolls the page back over it after.
  await expect(trophy).toBeInViewport()
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  await expect(trophy).toBeInViewport()
})
