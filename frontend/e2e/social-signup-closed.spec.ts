// Continue with Google where the environment takes no new accounts (VITE_SIGNUP_MODE=waitlist): a
// person who has one signs in, and a new one is told so and led to the waitlist. The refusal itself
// is the pre sign-up trigger's (backend/tests/unit/test_signin_link.py); the Cognito domain is mocked.
import { expect, test } from '@playwright/test'
import { REFUSED, mockCognitoDomain, storedSessions } from './cognitoDomain.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test('a person who has an account signs in with Google', async ({ page }) => {
  await mockApi(page)
  await mockCognitoDomain(page)
  await page.goto('/sign-in')
  await expect(page.getByText('Google works here if you already have an account.')).toBeVisible()
  await expect(page.getByText(/creates your account/)).toHaveCount(0)
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
})

test('a new person gets no account, is told so and is led to the waitlist', async ({ page }) => {
  await mockApi(page)
  await mockCognitoDomain(page, () => ({ error: 'invalid_request', description: REFUSED.signUpClosed }))
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Accounts are not open yet' })).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('new accounts are closed right now')
  await expect(page.getByRole('link', { name: 'Create an account' })).toHaveCount(0)
  expect(await storedSessions(page)).toEqual([])
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.getByRole('main').getByRole('link', { name: 'Join the waitlist' }).first().click()
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByLabel('Email')).toBeVisible()
})

test('the sign up page is the waitlist and offers no provider', async ({ page }) => {
  await mockApi(page)
  await page.goto('/sign-up')
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Continue with/ })).toHaveCount(0)
})
