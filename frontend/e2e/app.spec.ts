import { expect, test } from '@playwright/test'
import { emptyProgress } from '../src/test/fixtures.ts'
import { expectAccessible, expectNoHorizontalOverflow, generatedScenario, json, mockApi, problem, signIn } from './support.ts'

test.beforeEach(async ({ page }) => {
  await signIn(page)
})

test.describe('train', () => {
  test('generates a scenario, grades the answer and gives feedback', async ({ page }, testInfo) => {
    let authHeader: string | null = null
    await mockApi(page, {
      generate: async (route) => {
        authHeader = route.request().headers().authorization ?? null
        await json(route, generatedScenario, 201)
      },
    })
    await page.goto('/app/train')
    await expect(page.getByRole('heading', { level: 1, name: 'Train' })).toBeVisible()
    if (!testInfo.project.name.startsWith('phone')) {
      await expect(page.getByRole('navigation', { name: 'App' }).getByRole('link', { name: 'Train' })).toHaveAttribute('aria-current', 'page')
    }
    await expectAccessible(page)

    await page.getByRole('button', { name: 'Generate scenario' }).click()
    await expect(page.getByRole('article', { name: /^Email:/ })).toBeVisible()
    expect(authHeader).toMatch(/^Bearer [\w-]+\.[\w-]+\.[\w-]+$/)

    await page.getByRole('button', { name: 'Phishing' }).click()
    await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
    await expect(page.locator('article mark')).toHaveCount(2)
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })

  test('shows the daily limit on 429', async ({ page }) => {
    await mockApi(page, { generate: (route) => problem(route, 429, 'Too many requests') })
    await page.goto('/app/train')
    await page.getByRole('button', { name: 'Generate scenario' }).click()
    await expect(page.getByRole('heading', { name: 'You have reached today’s limit' })).toBeVisible()
    await expectAccessible(page)
  })

  test('explains a model error on 502', async ({ page }) => {
    await mockApi(page, { generate: (route) => problem(route, 502, 'Bad gateway', 'req-502') })
    await page.goto('/app/train')
    await page.getByRole('button', { name: 'Generate scenario' }).click()
    await expect(page.getByRole('alert')).toContainText('The model could not write a scenario this time.')
    await expect(page.getByRole('alert')).toContainText('Reference req-502.')
    await expectAccessible(page)
  })
})

test.describe('analyze', () => {
  test('checks a pasted message and shows the evidence', async ({ page }) => {
    await mockApi(page)
    await page.goto('/app/analyze')
    await expect(page.getByText(/What you paste is checked and then discarded/)).toBeVisible()
    await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://login.contoso-payroll.example.help today only.')
    await page.getByRole('button', { name: 'Check it' }).click()
    const result = page.getByRole('region', { name: 'Likely phishing' })
    await expect(result).toBeVisible()
    await expect(result.getByRole('list', { name: 'Warning signs' }).getByRole('listitem')).toHaveCount(2)
    await expect(result.getByRole('list', { name: 'What to do' }).getByRole('listitem')).toHaveCount(2)
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
})

test.describe('progress', () => {
  test('shows totals, channels, weakest signs and recent attempts', async ({ page }) => {
    await mockApi(page)
    await page.goto('/app/progress')
    await expect(page.getByRole('region', { name: 'Totals' })).toContainText('74%')
    await expect(page.getByRole('region', { name: 'Accuracy by channel' }).getByRole('listitem')).toHaveCount(3)
    await expect(page.getByRole('table', { name: 'Recent attempts' })).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })

  test('shows the empty state before any attempt', async ({ page }) => {
    await mockApi(page, { progress: (route) => json(route, emptyProgress) })
    await page.goto('/app/progress')
    await expect(page.getByRole('heading', { name: 'No attempts yet' })).toBeVisible()
    await expectAccessible(page)
  })
})

test('signing out returns home and locks the app again', async ({ page }, testInfo) => {
  await mockApi(page)
  await page.goto('/app/progress')
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
  if (testInfo.project.name.startsWith('phone')) {
    await page.getByRole('button', { name: 'Open menu' }).click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(/\/$/)
  expect(await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.accessToken')))).toEqual([])
  await page.goto('/app/train')
  await expect(page).toHaveURL(/\/sign-in$/)
})
