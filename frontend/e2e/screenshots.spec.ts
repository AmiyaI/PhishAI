// Captures every page for review into docs/screenshots. Skipped unless
// SCREENSHOTS=1, so the regular suite never rewrites the committed images.
import { expect, test, type Page } from '@playwright/test'
import { generatedScenario, json, mockApi, quotaExceeded, revealAll, signIn } from './support.ts'

test.skip(!process.env.SCREENSHOTS, 'Set SCREENSHOTS=1 to capture screenshots.')

/**
 * Element shots scroll the page, so the floating site header would cover them.
 * Only that header is hidden: scenario cards have header elements of their own.
 */
const HIDE_HEADER = 'body > header, #root > header, header.fixed { visibility: hidden; }'

async function capture(page: Page, name: string, project: string) {
  await revealAll(page)
  await page.screenshot({ path: `docs/screenshots/${project}/${name}.png`, fullPage: true, animations: 'disabled' })
}

test('public pages', async ({ page }, testInfo) => {
  await mockApi(page)
  const project = testInfo.project.name
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await capture(page, 'landing', project)

  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await demo.screenshot({ path: `docs/screenshots/${project}/demo-email-result.png`, animations: 'disabled', style: HIDE_HEADER })

  await demo.getByRole('tab', { name: 'Phone call' }).click()
  await expect(demo.getByText('Transcript')).toBeVisible()
  await demo.screenshot({ path: `docs/screenshots/${project}/demo-call.png`, animations: 'disabled', style: HIDE_HEADER })

  await demo.getByRole('tab', { name: 'Website' }).click()
  await expect(demo.getByRole('article', { name: /^Website:/ })).toBeVisible()
  await demo.screenshot({ path: `docs/screenshots/${project}/demo-website.png`, animations: 'disabled', style: HIDE_HEADER })

  for (const [path, name] of [
    ['/sign-in', 'sign-in'],
    ['/sign-up', 'sign-up'],
    ['/privacy', 'privacy'],
    ['/terms', 'terms'],
    ['/missing-page', 'not-found'],
  ] as const) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await capture(page, name, project)
  }
})

test('signed in pages', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { generate: (route) => json(route, generatedScenario, 201) })
  const project = testInfo.project.name

  await page.goto('/app/train')
  await page.getByRole('button', { name: 'Generate scenario' }).click()
  await page.getByRole('button', { name: 'Phishing' }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await capture(page, 'train', project)

  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://login.contoso-payroll.example.help today only.')
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toBeVisible()
  await capture(page, 'analyze', project)

  await page.goto('/app/progress')
  await expect(page.getByRole('region', { name: 'Totals' })).toBeVisible()
  await capture(page, 'progress', project)
})

test('daily limit', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { generate: (route) => quotaExceeded(route) })
  await page.goto('/app/train')
  await page.getByRole('button', { name: 'Generate scenario' }).click()
  await expect(page.getByRole('region', { name: 'You have reached today’s limit' })).toBeVisible()
  await capture(page, 'train-limit', testInfo.project.name)
})

test('phone menu', async ({ page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith('phone'), 'Only small screens have the menu.')
  await mockApi(page)
  await page.goto('/')
  await page.getByRole('button', { name: 'Open menu' }).click()
  await expect(page.getByRole('dialog', { name: 'Menu' }).getByRole('link', { name: 'FAQ' })).toBeVisible()
  await page.waitForTimeout(700)
  await page.screenshot({ path: `docs/screenshots/${testInfo.project.name}/menu.png` })
})
