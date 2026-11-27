// Hydration against the development build of React. A production build says nothing about an
// attribute that differs between the HTML the build wrote and the browser's first render (React does
// not repair one); the development build reports each as an error, so this fails on any such mismatch
// on every prerendered page, in a real browser. The light pages are also checked in jsdom
// (src/prerender/hydration.test.tsx).
import { expect, test } from '@playwright/test'
import { mockApi } from './support.ts'

for (const path of ['/', '/privacy', '/terms', '/sign-in', '/sign-up', '/confirm', '/forgot-password']) {
  test(`${path} hydrates with no mismatch of any kind`, async ({ page }) => {
    await mockApi(page)
    const problems: string[] = []
    page.on('console', (message) => {
      if (message.type() === 'error' || message.type() === 'warning') problems.push(message.text())
    })
    page.on('pageerror', (error) => problems.push(error.message))
    await page.goto(path, { waitUntil: 'networkidle' })
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    if (path === '/') await expect(page.getByRole('region', { name: 'Questions, answered' })).toBeVisible()
    await page.waitForTimeout(800)
    expect(problems.filter((problem) => !problem.includes('Download the React DevTools'))).toEqual([])
  })
}
