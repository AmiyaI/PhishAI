// Scenarios look like the company they are about: its logo, its colours, its layout, in
// every channel, theme and width, with the red flag marks still on top and nothing a
// visitor could click, type into or submit.
import { expect, test, type Locator, type Page } from '@playwright/test'
import { BRAND_CASES } from './brands.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi, showDemoScenario } from './support.ts'

const CHANNELS = [
  { tab: 'Email', article: /^Email:/, logo: 'paypal' },
  { tab: 'Phone call', article: /^Incoming call from/, logo: 'fedex' },
  { tab: 'Website', article: /^Website:/, logo: 'netflix' },
] as const

function demoRegion(page: Page): Locator {
  return page.getByRole('region', { name: 'Phishing or legitimate?' })
}

async function expectLogoDrawn(scope: Locator, slug: string) {
  const logos = scope.locator(`svg[data-logo="${slug}"]`)
  await expect(logos.first()).toBeVisible()
  for (const logo of await logos.all()) await expect(logo.locator('path')).toHaveCount(1)
}

for (const channel of CHANNELS) {
  test(`the shipped ${channel.tab.toLowerCase()} demo is branded, marked and accessible`, async ({ page }) => {
    await mockApi(page, { demo: 'shipped' })
    await page.goto('/#demo')
    const demo = demoRegion(page)
    await demo.getByRole('tab', { name: channel.tab }).click()
    const scenario = demo.getByRole('article', { name: channel.article })
    await expectLogoDrawn(scenario, channel.logo)
    await expect(scenario.locator('a, form, input, textarea, button, select')).toHaveCount(0)

    await demo.getByRole('button', { name: 'Phishing' }).click()
    await expect(demo.getByRole('heading', { name: /^(Correct|Not quite)$/ })).toBeVisible()
    // Every red flag is marked in the branded layout, numbered as in the list.
    const flags = await demo.getByRole('list', { name: 'Red flags' }).getByRole('listitem').count()
    const numbers = await scenario.locator('mark[data-flag]').evaluateAll((marks) => [...new Set(marks.map((mark) => mark.getAttribute('data-flag')))])
    expect(numbers.map(Number).sort((a, b) => a - b)).toEqual(Array.from({ length: flags }, (_, index) => index + 1))
    for (const mark of await scenario.locator('mark').all()) await expect(mark).toBeVisible()

    await expectNoHorizontalOverflow(page)
    await expectAccessible(page)
  })
}

for (const { name, why, scenario } of BRAND_CASES) {
  test(`${name}: ${why}`, async ({ page }) => {
    await mockApi(page)
    const article = await showDemoScenario(page, scenario)
    const { logo } = scenario.organization
    if (logo === null) {
      // Simple Icons has no logo for it: no logo is drawn anywhere, the name stands in.
      await expect(article.locator('svg[data-logo]')).toHaveCount(0)
    } else {
      await expectLogoDrawn(article, logo)
    }
    await expectNoHorizontalOverflow(page)
    await expectAccessible(page)
  })
}

test('pages without a scenario never request the logos', async ({ page }) => {
  const logoChunks: string[] = []
  page.on('request', (request) => {
    if (/\/assets\/logos-[\w-]+\.js$/.test(request.url())) logoChunks.push(request.url())
  })
  await mockApi(page, { demo: 'shipped' })
  for (const path of ['/privacy', '/terms', '/sign-in', '/missing-page']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  }
  expect(logoChunks).toEqual([])
})

test('the logos never block rendering: the landing page and its branded demo render first, and nothing moves when they arrive', async ({ page }) => {
  const logoChunks: string[] = []
  let release: () => void = () => undefined
  const arrived = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(/\/assets\/logos-[\w-]+\.js$/, async (route) => {
    logoChunks.push(route.request().url())
    await arrived
    await route.fallback()
  })
  // The demo as it ships: real companies with logos, PayPal first.
  await mockApi(page, { demo: 'shipped' })
  await page.goto('/')
  // Not preloaded by the page itself.
  const preloaded = await page.locator('link[rel="modulepreload"]').evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? ''))
  expect(preloaded.filter((href) => href.includes('logos-'))).toEqual([])

  // With the chunk held back, the page renders completely: the hero and the branded demo,
  // each logo an empty box of its final size.
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByRole('article', { name: /^Email: Your Microsoft account/ })).toBeVisible()
  const article = demoRegion(page).getByRole('article')
  await expect(article).toBeVisible()
  await expect.poll(() => logoChunks.length).toBe(1)
  expect(new URL(logoChunks[0] ?? '').origin).toBe(new URL(page.url()).origin)
  const logo = article.locator('svg[data-logo="paypal"]')
  await expect(logo).toHaveCount(1)
  await expect(logo.locator('path')).toHaveCount(0)
  const box = await logo.boundingBox()
  expect(box?.width ?? 0).toBeGreaterThan(10)
  expect(box?.height ?? 0).toBeGreaterThan(10)

  // Where everything in the scenario sits, relative to the scenario (the page may still be scrolling).
  const layout = () =>
    article.evaluate((root) => {
      const origin = root.getBoundingClientRect()
      return [root, ...root.querySelectorAll('svg, h3, p, span')].map((element) => {
        const rect = element.getBoundingClientRect()
        return [Math.round(rect.left - origin.left), Math.round(rect.top - origin.top), Math.round(rect.width), Math.round(rect.height)]
      })
    })
  const before = await layout()
  release()
  await expect(logo.locator('path')).toHaveCount(1)
  expect(await layout()).toEqual(before)
  expect(logoChunks).toHaveLength(1)
})
