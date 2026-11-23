// Scenarios look like the company they are about: its logo, its colours, its layout, in
// every channel, theme and width, with the red flag marks still on top and nothing a
// visitor could click, type into or submit.
import { expect, test, type Locator, type Page } from '@playwright/test'
import * as simpleIcons from 'simple-icons'
import type { SimpleIcon } from 'simple-icons'
import type { Scenario } from '../src/api/types.ts'
import { pathBounds } from '../src/scenario/brand/pathBounds.ts'
import { BRAND_CASES } from './brands.ts'
import { E2E_API_URL } from './env.ts'
import { ORGANIZATIONS, expectAccessible, expectNoHorizontalOverflow, json, mockApi } from './support.ts'

const CHANNELS = [
  { tab: 'Email', article: /^Email:/, logo: 'paypal' },
  { tab: 'Phone call', article: /^Incoming call from/, logo: 'fedex' },
  { tab: 'Website', article: /^Website:/, logo: 'netflix' },
] as const
const TAB = { email: 'Email', voice: 'Phone call', web: 'Website' } as const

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

async function showScenario(page: Page, scenario: Scenario): Promise<Locator> {
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=${scenario.type}`, (route) => json(route, { scenarios: [scenario] }))
  // A fresh document: the demo caches what it listed.
  await page.goto('about:blank')
  await page.goto('/#demo')
  const demo = demoRegion(page)
  await demo.getByRole('tab', { name: TAB[scenario.type] }).click()
  const article = demo.getByRole('article')
  await expect(article).toBeVisible()
  return article
}

for (const { name, why, scenario } of BRAND_CASES) {
  test(`${name}: ${why}`, async ({ page }) => {
    await mockApi(page)
    const article = await showScenario(page, scenario)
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

test('the logos load from this site, only once a scenario needs one, and move nothing when they arrive', async ({ page }) => {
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
  // The invented demo companies have no logo, and the hero's Microsoft is a wordmark.
  await mockApi(page)
  await page.goto('/')
  await expect(demoRegion(page).getByRole('article')).toBeVisible()
  expect(logoChunks).toEqual([])

  const robinhood = BRAND_CASES.find((brandCase) => brandCase.name === 'email-robinhood')
  if (!robinhood) throw new Error('The Robinhood case is missing.')
  const article = await showScenario(page, robinhood.scenario)
  await expect.poll(() => logoChunks.length).toBe(1)
  expect(new URL(logoChunks[0] ?? '').origin).toBe(new URL(page.url()).origin)
  // Where everything in the scenario sits, relative to the scenario (the page may still be scrolling).
  const layout = () =>
    article.evaluate((root) => {
      const origin = root.getBoundingClientRect()
      return [root, ...root.querySelectorAll('svg, h3, p, span')].map((element) => {
        const box = element.getBoundingClientRect()
        return [Math.round(box.left - origin.left), Math.round(box.top - origin.top), Math.round(box.width), Math.round(box.height)]
      })
    })
  await expect(article.locator('svg[data-logo] path')).toHaveCount(0)
  const before = await layout()
  release()
  await expect(article.locator('svg[data-logo] path').first()).toBeAttached()
  expect(await layout()).toEqual(before)
})

test('every logo is cropped to the box the browser measures for it', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-light', 'The geometry is the same in every project.')
  const icons = Object.values(simpleIcons as unknown as Record<string, unknown>).filter(
    (value): value is SimpleIcon => typeof value === 'object' && value !== null && 'path' in value && 'slug' in value,
  )
  const slugs = [...ORGANIZATIONS.values()].map((organization) => organization.logo).filter((slug) => slug !== null)
  await page.goto('/privacy')
  for (const slug of slugs) {
    const icon = icons.find((candidate) => candidate.slug === slug)
    if (!icon) throw new Error(`No icon for ${slug}`)
    const measured = await page.evaluate((d) => {
      const namespace = 'http://www.w3.org/2000/svg'
      const svg = document.createElementNS(namespace, 'svg')
      const path = document.createElementNS(namespace, 'path')
      path.setAttribute('d', d)
      svg.append(path)
      document.body.append(svg)
      const box = path.getBBox()
      svg.remove()
      return { x: box.x, y: box.y, width: box.width, height: box.height }
    }, icon.path)
    const computed = pathBounds(icon.path)
    for (const key of ['x', 'y', 'width', 'height'] as const) expect(computed[key], `${slug} ${key}`).toBeCloseTo(measured[key], 1)
  }
})
