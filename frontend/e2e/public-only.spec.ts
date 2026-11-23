// Runs against the build without Cognito settings.
import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test('the demo works without accounts', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate? Make the call.' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  expect(errors).toEqual([])
})

for (const path of ['/sign-in', '/sign-up', '/app/train']) {
  test(`${path} says sign in is not available`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: 'Sign in is not available' })).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
}
