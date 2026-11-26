import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

for (const path of ['/app', '/app/round', '/app/review', '/app/analyze', '/app/progress']) {
  test(`${path} sends a signed out visitor to sign in`, async ({ page }) => {
    await page.goto(path)
    await expect(page).toHaveURL(/\/sign-in$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in' })).toBeVisible()
  })
}

for (const [path, heading] of [
  ['/sign-in', 'Sign in'],
  ['/sign-up', 'Create your account'],
  ['/confirm', 'Check your email'],
  ['/forgot-password', 'Reset your password'],
] as const) {
  test(`${path} is accessible`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
}

test('sign in validates the form in the browser before calling Cognito', async ({ page }) => {
  await page.goto('/sign-in')
  await page.getByRole('main').getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Enter your email address.')).toBeVisible()
  await expect(page.getByLabel('Email')).toBeFocused()
})
