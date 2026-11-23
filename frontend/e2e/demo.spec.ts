import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

const CHANNELS = [
  { tab: 'Email', article: /^Email:/, plural: 'emails' },
  { tab: 'Phone call', article: /^Incoming call from/, plural: 'phone calls' },
  { tab: 'Website', article: /^Website:/, plural: 'websites' },
] as const

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

for (const channel of CHANNELS) {
  test(`demo: ${channel.tab} scenarios from first to score`, async ({ page }) => {
    await page.goto('/')
    const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
    await page.getByRole('main').getByRole('link', { name: 'Try the demo' }).first().click()
    await demo.getByRole('tab', { name: channel.tab }).click()

    for (let index = 0; index < 5; index++) {
      const scenario = demo.getByRole('article', { name: channel.article })
      await expect(scenario).toBeVisible()
      await expect(demo.getByText(`Scenario ${index + 1} of 5`)).toBeVisible()
      // Scenario content never links anywhere and its forms cannot submit.
      await expect(scenario.locator('a, form, input, textarea')).toHaveCount(0)

      await demo.getByRole('button', { name: index % 2 === 0 ? 'Phishing' : 'Legitimate' }).click()
      await expect(demo.getByRole('heading', { name: /^(Correct|Not quite)$/ })).toBeFocused()
      await demo.getByRole('button', { name: index === 4 ? 'See your score' : 'Next scenario' }).click()
    }

    await expect(demo.getByRole('heading', { name: new RegExp(`^You spotted \\d of 5 ${channel.plural}$`) })).toBeVisible()
    await expect(demo.getByRole('link', { name: 'Create a free account' })).toHaveAttribute('href', '/sign-up')
    await expectNoHorizontalOverflow(page)
  })
}

test('demo highlights the evidence for each red flag', async ({ page }) => {
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  const marks = demo.locator('article mark')
  await expect(marks).toHaveText(['northwind-bank-secure.example', 'within 24 hours or your account will be suspended'])
  await expect(demo.getByRole('list', { name: 'Red flags' }).getByRole('listitem')).toHaveCount(2)
})

test('demo calls show the transcript (the demo pool ships no audio)', async ({ page }) => {
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: 'Phone call' }).click()
  const call = demo.getByRole('article', { name: /^Incoming call from/ })
  await expect(call.getByText('Transcript')).toBeVisible()
  await expect(call.locator('audio')).toHaveCount(0)
})

test('demo state is accessible after answering', async ({ page }) => {
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expectAccessible(page)
})
