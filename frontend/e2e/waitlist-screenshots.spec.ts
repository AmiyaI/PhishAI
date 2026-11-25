// Captures the waitlist build's pages for review into docs/screenshots, next to the
// accounts build's (screenshots.spec.ts). Runs on the waitlist projects only
// (playwright.config.ts), and is skipped unless SCREENSHOTS=1, so the regular suite never
// rewrites the committed images.
import { expect, test, type Page } from '@playwright/test'
import { mockApi, revealAll } from './support.ts'

test.skip(!process.env.SCREENSHOTS, 'Set SCREENSHOTS=1 to capture screenshots.')

async function capture(page: Page, name: string, project: string) {
  await revealAll(page)
  const look = project.replace(/-waitlist$/, '')
  await page.screenshot({ path: `docs/screenshots/${look}/${name}.png`, fullPage: true, animations: 'disabled' })
}

test('waitlist pages', async ({ page }, testInfo) => {
  await mockApi(page)
  const project = testInfo.project.name
  await page.goto('/waitlist')
  await expect(page.getByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeVisible()
  await capture(page, 'waitlist', project)
  await page.getByLabel('Email').fill('dana@example.com')
  await page.getByRole('button', { name: 'Join the waitlist' }).click()
  await expect(page.getByRole('heading', { name: 'You are on the waitlist' })).toBeVisible()
  await capture(page, 'waitlist-success', project)
  await page.goto('/sign-in')
  await expect(page.getByRole('link', { name: 'Join the waitlist' })).toBeVisible()
  await capture(page, 'sign-in-waitlist', project)
})
