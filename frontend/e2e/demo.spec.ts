import { expect, test, type Locator, type Page } from '@playwright/test'
import { AUDIO_FAILED_MESSAGE } from '../src/scenario/labels.ts'
import { callScenario, SHIPPED_DEMO_AUDIO_URL } from '../src/test/fixtures.ts'
import { E2E_API_URL } from './env.ts'
import { expectAccessible, expectNoHorizontalOverflow, json, mockApi } from './support.ts'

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

// Red flag 1 points at the sender's domain, so after answering the email's
// header (subject, sender name and address) must stay on screen, with the
// address highlighted and not covered by anything, at every size and theme.
test('demo keeps the sender visible and highlighted after answering', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()

  const email = demo.getByRole('article', { name: /^Email:/ })
  const header = email.locator('header')
  await expect(header.getByRole('heading', { name: 'Unusual sign in attempt blocked' })).toBeVisible()
  await expect(header.getByText('Northwind Bank Security')).toBeVisible()
  await expect(header.getByText('alerts@northwind-bank-secure.example')).toBeVisible()
  const address = header.locator('mark')
  await expect(address).toHaveText('northwind-bank-secure.example')
  await expect(address).toBeVisible()
  await expect(demo.getByRole('list', { name: 'Red flags' }).getByRole('listitem').first()).toContainText('Lookalike domainnorthwind-bank-secure.example')

  // Nothing (such as the floating site header) is drawn over the highlight.
  const uncovered = await address.evaluate((mark) => {
    mark.scrollIntoView({ block: 'center', behavior: 'instant' })
    const box = mark.getBoundingClientRect()
    return mark.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
  })
  expect(uncovered).toBe(true)
})

test('demo calls show the transcript', async ({ page }) => {
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: 'Phone call' }).click()
  const call = demo.getByRole('article', { name: /^Incoming call from/ })
  await expect(call.getByText('Transcript')).toBeVisible()
})

async function openDemoCall(page: Page) {
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=voice`, (route) =>
    json(route, { scenarios: [callScenario('demo-voice-01', SHIPPED_DEMO_AUDIO_URL)] }),
  )
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: 'Phone call' }).click()
  return demo.getByRole('article', { name: /^Incoming call from/ })
}

/** Starts the player as the visitor's play button does (muted, so the test makes no sound). */
async function play(call: Locator): Promise<number> {
  return call.locator('audio').evaluate(async (audio: HTMLAudioElement) => {
    audio.muted = true
    await audio.play()
    return audio.duration
  })
}

test('a demo call plays the recording that ships with the site', async ({ page }) => {
  const call = await openDemoCall(page)
  await expect(call.locator('audio')).toHaveAttribute('src', SHIPPED_DEMO_AUDIO_URL)
  // The browser fetched and decoded the real MP3 (each demo clip is over 20 seconds).
  expect(await play(call)).toBeGreaterThan(10)
  await expect(call.getByText(AUDIO_FAILED_MESSAGE)).toHaveCount(0)
})

test('a demo recording that fails to load leaves a plain message and the transcript', async ({ page }) => {
  await page.route('**/voiceovers/demo-voice-01.mp3', (route) => route.fulfill({ status: 404, body: '' }))
  const call = await openDemoCall(page)
  await expect(play(call)).rejects.toThrow()
  await expect(call.getByText(AUDIO_FAILED_MESSAGE)).toBeVisible()
  await expect(call.locator('audio')).toHaveCount(0)
  await expect(call.getByText('Transcript', { exact: true })).toBeVisible()
  await expect(call.getByText(/six digit code/)).toBeVisible()
  await expectNoHorizontalOverflow(page)
})

test('demo state is accessible after answering', async ({ page }) => {
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expectAccessible(page)
})
