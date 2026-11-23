import { readdirSync } from 'node:fs'
import { relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { isRewrittenToIndex, readSpaRewrite } from '../scripts/hosting.ts'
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
  await expect(page.getByRole('link', { name: 'open an issue on GitHub' })).toHaveAttribute(
    'href',
    'https://github.com/AmiyaI/PhishAI/issues',
  )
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

test('Amplify serves every file the build publishes as itself, not as the app', () => {
  const rule = readSpaRewrite()
  const paths = readdirSync(BUILT_SITE, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => `/${relative(BUILT_SITE, `${entry.parentPath}/${entry.name}`)}`)
  expect(paths).toContain('/voiceovers/demo-voice-01.mp3')
  // index.html is the rewrite target itself.
  expect(paths.filter((path) => path !== '/index.html' && isRewrittenToIndex(rule, path))).toEqual([])
})
