import { expect, test, type Page } from '@playwright/test'
import { emptyProgress, progress } from '../src/test/fixtures.ts'
import { DANA, callerOf, json, mockApi, signIn, switchAccount, type ApiOverrides } from './support.ts'

const BOB = { sub: 'e2e-user-bob', email: 'bob@example.com' }

/** Dana has attempts and Bob has none, so the API answers by who is calling. */
const perAccount: ApiOverrides = {
  progress: (route) => json(route, callerOf(route) === BOB.sub ? emptyProgress : progress),
}

/** Client side navigation through the header: a link on desktop, inside the menu at phone width. */
async function goTo(page: Page, name: 'Progress' | 'Analyze') {
  const open = page.getByRole('button', { name: 'Open menu' })
  if (await open.isVisible()) {
    await open.click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('link', { name }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('link', { name }).click()
  }
}

test('a tab drops the first account’s data when another tab signs in as someone else', async ({ context, page }) => {
  await mockApi(page, perAccount)
  await signIn(page, DANA)
  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Dear Dana, your parcel is held')
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toBeVisible()
  await goTo(page, 'Progress')
  await expect(page.getByRole('region', { name: 'Totals' })).toBeVisible()
  await goTo(page, 'Analyze')
  await page.getByLabel('Message or link').fill('Still Dana’s draft')

  // A second tab in the same browser: same localStorage, so the account changes under the first tab.
  const other = await context.newPage()
  await mockApi(other, perAccount)
  await other.goto('/app/progress')
  await expect(other.getByRole('region', { name: 'Totals' })).toBeVisible()
  await switchAccount(other, BOB)

  await expect(page.getByLabel('Message or link')).toHaveValue('')
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toBeHidden()
  await goTo(page, 'Progress')
  await expect(page.getByRole('heading', { name: 'No attempts yet' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Totals' })).toBeHidden()
})

test('a tab leaves the app when another tab signs out', async ({ context, page }) => {
  await mockApi(page, perAccount)
  await signIn(page, DANA)
  await page.goto('/app/progress')
  await expect(page.getByRole('region', { name: 'Totals' })).toBeVisible()

  const other = await context.newPage()
  await other.goto('/')
  await other.evaluate(() => {
    for (const key of Object.keys(window.localStorage)) if (key.startsWith('CognitoIdentityServiceProvider.')) window.localStorage.removeItem(key)
  })

  await expect(page).toHaveURL(/\/$/)
  await expect(page.getByRole('region', { name: 'Totals' })).toBeHidden()
})
