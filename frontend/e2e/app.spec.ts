import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, learner, mockApi, signIn } from './support.ts'

test.beforeEach(async ({ page }) => {
  await signIn(page)
})

test.describe('analyze', () => {
  test('checks a pasted message and shows the evidence', async ({ page }) => {
    await mockApi(page)
    await page.goto('/app/analyze')
    await expect(page.getByText(/What you paste is checked and then discarded/)).toBeVisible()
    await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://adp-payroll-session.test today only.')
    await page.getByRole('button', { name: 'Check it' }).click()
    const result = page.getByRole('region', { name: 'Likely phishing' })
    await expect(result).toBeVisible()
    await expect(result.getByRole('list', { name: 'Warning signs' }).getByRole('listitem')).toHaveCount(2)
    await expect(result.getByRole('list', { name: 'What to do' }).getByRole('listitem')).toHaveCount(2)
    // What the check earned shows quietly beside the verdict.
    await expect(page.getByText('for checking a message.')).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
})

test.describe('progress', () => {
  test('shows the level, streak, accuracy, red flags, lean and achievements', async ({ page }) => {
    await mockApi(page)
    await page.goto('/app/progress')
    await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
    for (const name of ['Level', 'Daily streak', 'Accuracy by channel', 'Red flags', 'How your calls lean', 'Achievements']) {
      await expect(page.getByRole('region', { name })).toBeVisible()
    }
    await expect(page.getByRole('region', { name: 'Accuracy by channel' }).getByRole('listitem')).toHaveCount(3)
    await expect(page.getByRole('link', { name: 'Start your first round' })).toHaveCount(0)
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })

  test('invites a brand new learner to the first round', async ({ page }) => {
    await mockApi(page, { learner: learner({ start: 'new' }) })
    await page.goto('/app/progress')
    await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
    await expect(page.getByText('Your numbers start with your first round.')).toBeVisible()
    await expect(page.getByRole('link', { name: 'Start your first round' })).toHaveAttribute('href', '/app/round')
    for (const name of ['Level', 'Daily streak', 'Accuracy by channel', 'Achievements']) {
      await expect(page.getByRole('region', { name })).toBeVisible()
    }
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
})

test('signing out returns home and locks the app again', async ({ page }, testInfo) => {
  await mockApi(page)
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
  if (testInfo.project.name.startsWith('phone')) {
    await page.getByRole('button', { name: 'Open menu' }).click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(/\/$/)
  expect(await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.accessToken')))).toEqual([])
  for (const path of ['/app', '/app/round']) {
    await page.goto(path)
    await expect(page).toHaveURL(/\/sign-in$/)
  }
})
