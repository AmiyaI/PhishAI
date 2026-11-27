import { readdirSync } from 'node:fs'
import { relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { readRewrites, serve } from '../scripts/rewrites.ts'
import { CONTACT_EMAIL } from '../src/site/contact.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test('landing page shows the headline and the primary action in the first screen', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveTitle(/PhishAI/)
  const heading = page.getByRole('heading', { level: 1 })
  await expect(heading).toHaveText('Spot phishing without learning it the hard way')
  const cta = page.getByRole('main').getByRole('link', { name: 'Try the demo' }).first()
  await expect(cta).toBeInViewport()
  await expectNoHorizontalOverflow(page)
})

test('sharing and canonical URLs are absolute, from VITE_SITE_URL', async ({ page, baseURL }) => {
  await page.goto('/')
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute('content', `${baseURL}/brand/og-image.png`)
  await expect(page.locator('meta[name="twitter:image"]')).toHaveAttribute('content', `${baseURL}/brand/og-image.png`)
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${baseURL}/`)
  const image = await page.request.get(`${baseURL}/brand/og-image.png`)
  expect(image.headers()['content-type']).toBe('image/png')
  await page.goto('/privacy')
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${baseURL}/privacy`)
  const questions = page.locator('section').filter({ has: page.getByRole('heading', { level: 2, name: 'Questions' }) })
  await expect(questions.getByRole('link', { name: CONTACT_EMAIL })).toHaveAttribute('href', `mailto:${CONTACT_EMAIL}`)
  await page.goto('/a-link-that-does-not-exist')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
})

test('landing page is accessible', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('article', { name: /^Email:/ }).first()).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('theme follows the system, toggles and is remembered', async ({ page }, testInfo) => {
  await page.goto('/')
  const system = testInfo.project.use.colorScheme === 'light' ? 'light' : 'dark'
  const other = system === 'light' ? 'dark' : 'light'
  await expect(page.locator('html')).toHaveAttribute('data-theme', system)

  await page.getByRole('button', { name: `Switch to ${other} theme` }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', other)
  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', other)
  await expectAccessible(page)
})

test('FAQ answers open and close', async ({ page }) => {
  await page.goto('/#faq')
  const question = page.getByText('What happens to a message I paste into the analyzer?')
  await question.click()
  await expect(page.getByText('It is checked and then discarded.', { exact: false })).toBeVisible()
  await question.click()
  await expect(page.getByText('It is checked and then discarded.', { exact: false })).toBeHidden()
})

test('the mobile menu traps focus and closes on Escape', async ({ page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith('phone'), 'The menu button only shows on small screens.')
  await page.goto('/')
  const toggle = page.getByRole('button', { name: 'Open menu' })
  await toggle.click()
  const menu = page.getByRole('dialog', { name: 'Menu' })
  await expect(menu.getByRole('link', { name: 'FAQ' })).toBeVisible()
  for (let step = 0; step < 10; step++) await page.keyboard.press('Tab')
  expect(await page.evaluate(() => document.activeElement?.closest('header, [role="dialog"]') !== null)).toBe(true)
  await page.keyboard.press('Escape')
  await expect(menu).toBeHidden()
  await expect(page.getByRole('button', { name: 'Open menu' })).toBeFocused()
})

for (const [path, heading] of [
  ['/privacy', 'Privacy'],
  ['/terms', 'Terms'],
  ['/a-link-that-does-not-exist', 'This link leads nowhere'],
] as const) {
  test(`${path} renders and is accessible`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
}

// The site these tests run against, as vite build wrote it (playwright.config.ts).
const BUILT_SITE = fileURLToPath(new URL('../.e2e/accounts/', import.meta.url))

test('Amplify serves every file the build publishes as itself, and each page from its own file', () => {
  const rules = readRewrites()
  const paths = readdirSync(BUILT_SITE, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => `/${relative(BUILT_SITE, `${entry.parentPath}/${entry.name}`)}`)
  expect(paths).toContain('/voiceovers/demo-voice-01.mp3')
  expect(paths).toContain('/privacy.html')
  const files = new Set(paths)
  // Every file is itself, except a page's file name, which is redirected to the page's address.
  expect(paths.filter((path) => serve(rules, files, path).file !== path && serve(rules, files, path).status !== 301)).toEqual([])
  expect(serve(rules, files, '/privacy')).toEqual({ file: '/privacy.html', status: 200 })
  expect(serve(rules, files, '/app/progress')).toEqual({ file: '/app.html', status: 200 })
  expect(serve(rules, files, '/a-link-that-does-not-exist')).toEqual({ file: '/404.html', status: 404 })
})

test('the How it works line joins the first and last numbers, and no preview cuts its red flag', async ({ page }) => {
  // The composed final state: no reveal still moving the steps.
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/#how-it-works')
  const section = page.locator('#how-it-works')
  await expect(section.locator('.step-number')).toHaveCount(3)
  for (const width of [390, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    const ends = await section.evaluate((root) => {
      const line = root.querySelector('.steps-line')?.getBoundingClientRect()
      const numbers = [...root.querySelectorAll('.step-number')].map((number) => number.getBoundingClientRect())
      const first = numbers[0]
      const last = numbers.at(-1)
      if (!line || !first || !last) throw new Error('no line or numbers')
      const across = line.width > line.height
      // And it passes through every number's centre on the other axis.
      const offAxis = Math.max(
        ...numbers.map((number) =>
          across ? Math.abs(line.top + line.height / 2 - (number.top + number.height / 2)) : Math.abs(line.left + line.width / 2 - (number.left + number.width / 2)),
        ),
      )
      return across
        ? { start: line.left - (first.left + first.width / 2), end: line.right - (last.left + last.width / 2), offAxis }
        : { start: line.top - (first.top + first.height / 2), end: line.bottom - (last.top + last.height / 2), offAxis }
    })
    expect(ends.offAxis, `through the numbers at ${String(width)}`).toBeLessThanOrEqual(2)
    expect(Math.abs(ends.start), `start at ${String(width)}`).toBeLessThanOrEqual(2)
    expect(Math.abs(ends.end), `end at ${String(width)}`).toBeLessThanOrEqual(2)
    // The quoted red flag wraps rather than being cut: no ellipsis, and every line of it inside its box.
    const shown = await section.locator('.step-preview mark').first().evaluate((mark) => {
      const holder = mark.parentElement
      if (!holder) return 'no holder'
      const style = getComputedStyle(holder)
      if (style.textOverflow === 'ellipsis' || style.whiteSpace === 'nowrap') return `cut: ${style.textOverflow} ${style.whiteSpace}`
      const box = holder.getBoundingClientRect()
      const outside = [...mark.getClientRects()].filter((line) => line.left < box.left - 4 || line.right > box.right + 4)
      return outside.length === 0 ? 'whole' : `${String(outside.length)} lines outside ${JSON.stringify(box)}`
    })
    expect(shown, `flag at ${String(width)}`).toBe('whole')
  }
})
