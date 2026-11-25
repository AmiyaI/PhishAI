// Captures every page for review into docs/screenshots. Skipped unless
// SCREENSHOTS=1, so the regular suite never rewrites the committed images.
import { expect, test, type Locator, type Page } from '@playwright/test'
import type { Scenario } from '../src/api/types.ts'
import { stakes } from '../src/features/landing/stakes.ts'
import { served } from '../src/test/served.ts'
import { BRAND_CASES } from './brands.ts'
import { E2E_API_URL } from './env.ts'
import { ORGANIZATIONS, SHIPPED_DEMO, generatedScenario, json, mockApi, quotaExceeded, revealAll, signIn } from './support.ts'

test.skip(!process.env.SCREENSHOTS, 'Set SCREENSHOTS=1 to capture screenshots.')

/**
 * Captures one element. Element shots scroll the page, so the floating site
 * header would cover them; it is hidden for the shot, found as the page's
 * banner landmark. A stylesheet rule on `header` once hid the scenario card's
 * own header too (subject and sender), which left a blank band where red flag
 * 1 points, so every header inside the element must still be visible.
 */
async function shootElement(page: Page, element: Locator, path: string) {
  // Resolved once (it throws if there is no banner): a hidden banner leaves the
  // accessibility tree, so it could not be found by role again to show it.
  const banner = await page.getByRole('banner').elementHandle()
  await banner.evaluate((node) => {
    node.style.visibility = 'hidden'
  })
  try {
    for (const header of await element.locator('header').all()) await expect(header).toBeVisible()
    await element.screenshot({ path, animations: 'disabled' })
  } finally {
    await banner.evaluate((node) => {
      node.style.visibility = ''
    })
    await banner.dispose()
  }
}

async function capture(page: Page, name: string, project: string) {
  await revealAll(page)
  await page.screenshot({ path: `docs/screenshots/${project}/${name}.png`, fullPage: true, animations: 'disabled' })
}

/** Waits until every logo in the element has its path, so no shot shows an empty logo box. */
async function logosDrawn(element: Locator) {
  for (const logo of await element.locator('svg[data-logo]').all()) await expect(logo.locator('path')).toHaveCount(1)
}

test('public pages', async ({ page }, testInfo) => {
  // The demo as it ships: real companies, with their logos and colours.
  await mockApi(page, { demo: 'shipped' })
  const project = testInfo.project.name
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Ready to test your instincts?' })).toBeAttached()
  await capture(page, 'landing', project)
  const hero = page.locator('figure').filter({ has: page.getByRole('article', { name: /^Email:/ }) }).first()
  await shootElement(page, hero, `docs/screenshots/${project}/hero-example.png`)

  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await logosDrawn(demo)
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expect(demo.getByRole('article', { name: /^Email:/ }).locator('header mark')).toHaveText('security@paypal-security-verify.com')
  await shootElement(page, demo, `docs/screenshots/${project}/demo-email-result.png`)

  await demo.getByRole('tab', { name: 'Phone call' }).click()
  await expect(demo.getByText('Transcript', { exact: true })).toBeVisible()
  await logosDrawn(demo)
  await shootElement(page, demo, `docs/screenshots/${project}/demo-call.png`)

  await demo.getByRole('tab', { name: 'Website' }).click()
  await expect(demo.getByRole('article', { name: /^Website:/ })).toBeVisible()
  await logosDrawn(demo)
  await demo.getByRole('button', { name: 'Phishing' }).click()
  await expect(demo.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await shootElement(page, demo, `docs/screenshots/${project}/demo-website.png`)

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

/**
 * The landing page's luminous sections, each on its own: the hero as the
 * first screen shows it (and at 1440 wide, and on a short laptop screen, on
 * desktop), why this matters, the key features, how it works, the tagline's envelope once its
 * scroll sequence has played, the prism, and the final call to action.
 */
test('landing moments', async ({ page }, testInfo) => {
  await mockApi(page, { demo: 'shipped' })
  const project = testInfo.project.name
  const dir = `docs/screenshots/${project}`
  const sizes = project.startsWith('desktop')
    ? ([[null, 'hero'], [{ width: 1440, height: 900 }, 'hero-1440'], [{ width: 1366, height: 657 }, 'hero-1366x657']] as const)
    : ([[null, 'hero']] as const)
  for (const [size, name] of sizes) {
    if (size) await page.setViewportSize(size)
    await page.goto('/')
    await expect(page.locator('[data-art="hero-fish"] img')).toHaveJSProperty('complete', true)
    await page.waitForTimeout(1600)
    await page.screenshot({ path: `${dir}/${name}.png` })
  }
  if (project.startsWith('desktop')) await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto('/')
  // The sections below the demo are the page's second chunk: let them arrive before scrolling through, so every
  // entrance sees itself pass (on a slow machine the chunk can land after the scroll has gone by).
  await expect(page.getByRole('region', { name: 'Ready to test your instincts?' })).toBeAttached()
  await revealAll(page)
  for (const [region, name] of [
    [stakes.heading, 'why-it-matters'],
    ['Key features', 'benefits'],
    ['How it works', 'how-it-works'],
    ['What PhishAI teaches', 'trace'],
    ['One message in. Its red flags out.', 'prism'],
    ['Ready to test your instincts?', 'final-cta'],
  ] as const) {
    const section = page.getByRole('region', { name: region })
    await section.scrollIntoViewIfNeeded()
    // Centre it, so a scroll driven sequence is at its composed state.
    await section.evaluate((element) => {
      element.scrollIntoView({ block: 'center', behavior: 'instant' })
    })
    await page.waitForTimeout(900)
    await shootElement(page, section, `${dir}/${name}.png`)
  }
})

test('signed in pages', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { generate: (route) => json(route, generatedScenario, 201) })
  const project = testInfo.project.name

  await page.goto('/app/train')
  await page.getByRole('button', { name: 'Generate scenario' }).click()
  // The scenario as the learner first sees it, in its frame, before the answer.
  await expect(page.getByRole('button', { name: 'Phishing' })).toBeVisible()
  await capture(page, 'train-scenario', project)
  await page.getByRole('button', { name: 'Phishing' }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await capture(page, 'train', project)

  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://adp-payroll-session.test today only.')
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toBeVisible()
  await capture(page, 'analyze', project)

  await page.goto('/app/progress')
  await expect(page.getByRole('region', { name: 'Totals' })).toBeVisible()
  await capture(page, 'progress', project)
})

test('error page', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  // A page whose chunk is gone after a deploy shows the branded error page.
  await page.route(/\/assets\/TrainPage-[\w-]+\.js$/, (route) => route.abort('failed'))
  await page.goto('/app/train')
  await expect(page.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeVisible()
  await capture(page, 'page-error', testInfo.project.name)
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

const CHANNEL_TAB = { email: 'Email', voice: 'Phone call', web: 'Website' } as const

/** Shows one scenario as the demo's first, and captures the scenario alone. */
async function shootScenario(page: Page, scenario: Scenario, path: string) {
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=${scenario.type}`, (route) => json(route, { scenarios: [scenario] }))
  // A fresh document each time: the demo caches what it listed.
  await page.goto('about:blank')
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: CHANNEL_TAB[scenario.type] }).click()
  const article = demo.getByRole('article')
  await expect(article).toBeVisible()
  await logosDrawn(article)
  await shootElement(page, article, path)
}

// One shot per company: the shipped demo's (PayPal, Target, Apple, Spotify, Google,
// FedEx, Chase, Wells Fargo, Verizon, Netflix, Bank of America, eBay, Dropbox), and the
// cases in brands.ts for very light and black colours and wordmarks.
test('branded scenarios', async ({ page }, testInfo) => {
  test.setTimeout(120_000)
  await mockApi(page)
  const project = testInfo.project.name
  for (const stored of SHIPPED_DEMO) {
    const scenario = served(stored, ORGANIZATIONS)
    await shootScenario(page, scenario, `docs/screenshots/${project}/brands/${scenario.type}-${scenario.organization.id}.png`)
  }
  for (const { name, scenario } of BRAND_CASES) {
    await shootScenario(page, scenario, `docs/screenshots/${project}/brands/${name}.png`)
  }
})
