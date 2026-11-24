// What a visitor sees when the API and the site disagree, or a page cannot render: the
// deploy applies the API before it publishes the site, and a rollback does the same with
// the older version, so for a while a page can talk to an API of another version
// (docs/architecture.md, Deploys). The page must degrade to its "try again" state or a
// branded error page, never a blank page or React Router's default error screen.
import { expect, test } from '@playwright/test'
import { demoScenarios } from '../src/test/fixtures.ts'
import { E2E_API_URL } from './env.ts'
import { expectAccessible, json, mockApi, signIn } from './support.ts'

test('scenarios from an older API without their organization show the try again state', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await mockApi(page)
  let older = true
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=email`, (route) =>
    json(route, { scenarios: demoScenarios('email').map((scenario) => (older ? { ...scenario, organization: undefined } : scenario)) }),
  )
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await expect(demo.getByRole('alert')).toHaveText(/PhishAI is being updated right now\. Try again in a moment\./)
  // The rest of the page is unaffected.
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expectAccessible(page)

  older = false
  await demo.getByRole('button', { name: 'Try again' }).click()
  await expect(demo.getByRole('article', { name: /^Email:/ })).toBeVisible()
  expect(errors).toEqual([])
})

test('a page that cannot load shows a branded error page inside the site, with a way back', async ({ page }) => {
  await signIn(page)
  await mockApi(page)
  // After a deploy, an open tab may ask for a chunk the new release no longer has.
  await page.route(/\/assets\/TrainPage-[\w-]+\.js$/, (route) => route.abort('failed'))
  await page.goto('/app/train')
  const main = page.getByRole('main')
  await expect(main.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeVisible()
  await expect(page).toHaveTitle('Something went wrong · PhishAI')
  await expect(page.getByText('Unexpected Application Error')).toHaveCount(0)
  await expect(main.getByRole('button', { name: 'Reload the page' })).toBeVisible()
  await expect(main.getByRole('link', { name: 'Back to home' })).toHaveAttribute('href', '/')
  await expectAccessible(page)

  await page.unroute(/\/assets\/TrainPage-[\w-]+\.js$/)
  await main.getByRole('button', { name: 'Reload the page' }).click()
  await expect(page.getByRole('button', { name: 'Generate scenario' })).toBeVisible()
})
