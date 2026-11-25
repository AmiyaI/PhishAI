// Runs against the build with accounts in open mode. A tab on it outlives the build when
// signup_mode switches to waitlist: the user pool closes sign up minutes before the new
// site is published (infra/README.md, Waitlist). The page follows Cognito's refusal
// (src/site/signupMode.ts) instead of saying the password is wrong.
import { expect, test, type Route } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, json, mockApi, mockCognito, problem } from './support.ts'

const CLOSED = { error: 'NotAuthorizedException', message: 'SignUp is not permitted for this user pool' }

async function signUp(page: import('@playwright/test').Page) {
  await page.goto('/sign-up')
  await page.getByLabel('Email').fill('dana@example.com')
  await page.getByLabel('Password').fill('Correct horse 1!')
  await page.getByRole('button', { name: 'Create account' }).click()
}

test('sign up refused by a closed user pool leads to the waitlist with the address kept', async ({ page }) => {
  const joins: unknown[] = []
  await mockApi(page, {
    waitlist: async (route: Route) => {
      joins.push(route.request().postDataJSON())
      await json(route, { status: 'received' }, 202)
    },
  })
  const calls = await mockCognito(page, { SignUp: CLOSED })
  await signUp(page)
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveText('Sign up is closed right now. Join the waitlist instead.')
  await expect(page.getByText('Email or password is incorrect.')).toHaveCount(0)
  await expect(page.getByLabel('Email')).toHaveValue('dana@example.com')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.getByRole('button', { name: 'Join the waitlist' }).click()
  await expect(page.getByRole('heading', { name: 'You are on the waitlist' })).toBeVisible()
  expect(calls).toEqual(['SignUp'])
  expect(joins).toEqual([{ email: 'dana@example.com', consentVersion: '2026-11-25' }])
  // Every entry point follows the live mode from then on.
  await page.getByRole('link', { name: 'Sign in' }).first().click()
  await expect(page.getByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
})

test('while the pool refuses and the API still says open, the page says a switch is under way', async ({ page }) => {
  await mockApi(page, { waitlist: (route: Route) => problem(route, 409, 'signup_open') })
  await mockCognito(page, { SignUp: CLOSED })
  await signUp(page)
  await expect(page).toHaveURL(/\/waitlist$/)
  await page.getByRole('button', { name: 'Join the waitlist' }).click()
  await expect(page.getByRole('alert')).toHaveText('Accounts are being switched over right now. Try again in a few minutes.')
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('link', { name: 'Create an account' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Reload the page' })).toBeVisible()
  await expectAccessible(page)
})
