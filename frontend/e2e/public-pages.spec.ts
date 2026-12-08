// Every public page of each build variant (accounts, no accounts, waitlist mode) starts under the deployed
// Content-Security-Policy with no violation, no console error and no uncaught error, in Chromium and,
// through the csp-firefox and csp-webkit projects (playwright.config.ts), in Firefox and WebKit. The static page the
// build wrote and the app that replaces it are both on the way: the test waits for the app to be ready.
import { expect, test } from '@playwright/test'
import { PUBLIC_PAGES } from '../src/site/seo/pages.ts'
import { enforcePolicy, violations } from './policy.ts'
import { mockApi } from './support.ts'

for (const entry of PUBLIC_PAGES) {
  test(`the public site runs under the deployed policy: ${entry.path} starts with no violation and no console error`, async ({ page, baseURL }) => {
    if (!baseURL) throw new Error('baseURL is not set.')
    const problems: string[] = []
    page.on('console', (message) => {
      // Errors only: Firefox warns, as it always did, about the route preload's image link whose media does not match (boot script).
      if (message.type() === 'error') problems.push(message.text())
    })
    page.on('pageerror', (error) => problems.push(error.message))
    await mockApi(page)
    await enforcePolicy(page, baseURL)
    await page.goto(entry.path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    // The app has replaced the static page (a redirect, such as sign up to the waitlist, has been followed).
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    await page.waitForTimeout(500)
    expect(await violations(page)).toEqual([])
    expect(problems).toEqual([])
  })
}
