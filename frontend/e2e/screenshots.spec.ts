// Captures every page for review into docs/screenshots. Skipped unless
// SCREENSHOTS=1, so the regular suite never rewrites the committed images.
import { expect, test, type Locator, type Page } from '@playwright/test'
import type { Scenario } from '../src/api/types.ts'
import { checkPage } from '../src/features/check/content.ts'
import { stakes } from '../src/features/landing/stakes.ts'
import { outOfPractice } from '../src/test/progression.ts'
import { served } from '../src/test/served.ts'
import { BRAND_CASES } from './brands.ts'
import { HARD_ROUND_ITEMS } from './learner.ts'
import { BADGE_SHEET_URL, E2E_API_URL } from './env.ts'
import { ORGANIZATIONS, SHIPPED_DEMO, json, learner, mockApi, revealAll, signIn } from './support.ts'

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
test('checker, guides and pages for firms', async ({ page }, testInfo) => {
  await mockApi(page)
  const project = testInfo.project.name
  for (const [path, name] of [
    ['/check', 'check'],
    ['/guides', 'guides'],
    ['/guides/fake-payment-emails', 'guide'],
    ['/guides/bank-phone-scams', 'guide-call'],
    ['/guides/clicked-a-phishing-link', 'guide-clicked'],
    ['/guides/text-message-scams', 'guide-texts'],
    ['/teams', 'teams'],
    ['/brand-watch', 'brand-watch'],
  ] as const) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await logosDrawn(page.getByRole('main'))
    await capture(page, name, project)
  }
})

test('answers of the checker', async ({ page }, testInfo) => {
  await mockApi(page)
  const project = testInfo.project.name
  await page.goto('/check')
  await page.getByRole('button', { name: /^A name in the wrong place/ }).click()
  await expect(page.locator('[data-outcome]')).toBeVisible()
  await capture(page, 'check-result', project)
  await page.getByRole('button', { name: checkPage.clear }).click()
  await page.getByLabel(checkPage.field).fill('Your account is limited. Help: https://www.paypal.com/help Restore it now at https://paypa1-secure.com/login')
  await page.keyboard.press('Enter')
  await expect(page.locator('[data-other]')).toBeVisible()
  await capture(page, 'check-several', project)
  // The other kinds of answer, next to the danger above: a caution, a true domain, and an address with nothing against it.
  for (const [address, outcome, name] of [
    ['https://bücher.example/', 'careful', 'check-caution'],
    ['https://www.chase.com/', 'known', 'check-true-domain'],
    ['https://unknown-shop.example/', 'nothing', 'check-nothing-found'],
  ] as const) {
    await page.getByRole('button', { name: checkPage.clear }).click()
    await page.getByLabel(checkPage.field).fill(address)
    await page.keyboard.press('Enter')
    await expect(page.locator('[data-outcome]')).toHaveAttribute('data-outcome', outcome)
    await capture(page, name, project)
  }
})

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

/** Home, then the Start button (or Prepare, when the round needs messages written first). */
async function startFromHome(page: Page) {
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
  await page.getByRole('link', { name: /^(Start a round|Start your first round|Prepare my round)$/ }).click()
}

test('home', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level 3 · / })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Your next round is ready' })).toBeVisible()
  await capture(page, 'home', testInfo.project.name)
})

test('home for a new learner', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { learner: learner({ start: 'new' }) })
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level 1 · / })).toBeVisible()
  await capture(page, 'home-new', testInfo.project.name)
})

test('round', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  const project = testInfo.project.name
  await startFromHome(page)
  // The first message as the learner first sees it, in its frame, before the answer.
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Phishing' })).toBeVisible()
  await capture(page, 'round', project)
  await page.getByRole('button', { name: 'Phishing' }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await capture(page, 'round-feedback', project)
})

test('round moments', async ({ page }, testInfo) => {
  await signIn(page)
  const project = testInfo.project.name
  // A hard item caught as the third right answer in a row: untagged before the answer, then the
  // "Hard" tag with the glint and the run's label.
  const fake = learner({ openAnswered: 2 }, HARD_ROUND_ITEMS)
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 3 of 8' })).toBeVisible()
  await expect(page.getByText('Hard', { exact: true })).toHaveCount(0)
  await capture(page, 'round-hard', project)
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(2) === 'phishing' ? 'Phishing' : 'Legitimate' }).click()
  await expect(page.getByText('Hard one. You caught it.', { exact: true })).toBeVisible()
  await expect(page.getByText('Hard', { exact: true })).toBeVisible()
  await page.waitForTimeout(900)
  await capture(page, 'round-hard-caught', project)
  // A miss: no light and no red, the explanation first.
  await page.getByRole('button', { name: 'Next message' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(3) === 'phishing' ? 'Legitimate' : 'Phishing' }).click()
  await expect(page.getByRole('heading', { level: 2, name: 'Not quite' })).toBeVisible()
  // The miss was on a hard one: the heading says "a hard one" to a screen reader, and a plain sentence follows the outcome.
  await expect(page.getByRole('heading', { level: 1, name: /^Message 4 of 8\s*,\s*a hard one$/ })).toBeVisible()
  await expect(page.getByText('This was one of the harder ones.', { exact: true })).toBeVisible()
  await expect(page.getByText('Hard', { exact: true })).toHaveCount(0)
  await page.waitForTimeout(600)
  await capture(page, 'round-miss', project)
  // An achievement earned in the round: the summary reveals its badge large, with its volume, once formed.
  const finishing = learner({ openAnswered: 7, earned: [] })
  await mockApi(page, { learner: finishing })
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-rounds-note', 'seen')
  })
  await page.goto('/app/round')
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: finishing.answerOf(7) === 'phishing' ? 'Phishing' : 'Legitimate' }).click()
  await page.getByRole('button', { name: 'See your results' }).click()
  await expect(page.getByRole('note', { name: 'Achievement earned' }).locator('.badge-art[data-volume]')).toBeVisible()
  await page.waitForTimeout(2200)
  await capture(page, 'round-achievement', project)
})

test('round on a short laptop screen', async ({ page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith('desktop'), 'A laptop size only applies on desktop.')
  await signIn(page)
  await mockApi(page)
  await page.setViewportSize({ width: 1366, height: 657 })
  await startFromHome(page)
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Phishing' })).toBeVisible()
  await page.waitForTimeout(700)
  // The viewport only: what a laptop shows before any scrolling.
  await page.screenshot({ path: `docs/screenshots/${testInfo.project.name}/round-1366.png`, animations: 'disabled' })
})

test('round summary', async ({ page }, testInfo) => {
  test.slow()
  await signIn(page)
  const fake = learner()
  await mockApi(page, { learner: fake })
  await startFromHome(page)
  for (let index = 0; index < 8; index++) {
    await expect(page.getByRole('heading', { level: 1, name: `Message ${String(index + 1)} of 8` })).toBeVisible()
    await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(index) === 'phishing' ? 'Phishing' : 'Legitimate' }).click()
    await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
    await page.getByRole('button', { name: index === 7 ? 'See your results' : 'Next message' }).click()
  }
  // The regular learner is at 262 XP and level 4 starts at 300: this round levels up.
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeVisible()
  await expect(page.getByText('New level', { exact: true })).toBeVisible()
  // The whole moment, after the page settles: about 1.8 s at most (src/reward/ladder.ts).
  await page.waitForTimeout(2200)
  await capture(page, 'round-summary', testInfo.project.name)
})

test('round preparing', async ({ page }, testInfo) => {
  await signIn(page)
  // Writing a message never finishes, so the preparing screen holds.
  const never = () => new Promise<void>(() => undefined)
  await mockApi(page, {
    learner: learner({ practice: { status: 'preparing', itemsNeeded: 3, fillsAvailable: 4, freshRoundsLeft: 17 } }),
    fill: never,
  })
  await startFromHome(page)
  await expect(page.getByRole('heading', { level: 1, name: 'Preparing your round' })).toBeVisible()
  await capture(page, 'round-preparing', testInfo.project.name)
})

test('round expired', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { learner: learner({ openAnswered: 2, expired: true }) })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'This round timed out' })).toBeVisible()
  await capture(page, 'round-expired', testInfo.project.name)
})

test('out of practice', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { learner: learner({ practice: outOfPractice }) })
  await page.goto('/app')
  await expect(page.getByRole('heading', { name: 'There is no new round to start right now' })).toBeVisible()
  await capture(page, 'out-of-practice', testInfo.project.name)
})

test('review', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page, { learner: learner({ reviews: 2 }) })
  await page.goto('/app/review')
  await expect(page.getByRole('heading', { level: 1, name: 'Review' })).toBeVisible()
  await expect(page.getByRole('article').first()).toBeVisible()
  await capture(page, 'review', testInfo.project.name)
})

test('progress', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  await page.goto('/app/progress')
  await expect(page.getByRole('region', { name: 'Accuracy by channel' })).toBeVisible()
  await capture(page, 'progress', testInfo.project.name)
  // One achievement up close: the detail dialog over the page.
  await page.getByRole('region', { name: 'Achievements' }).getByRole('button', { name: 'No overreach' }).click()
  await expect(page.getByRole('dialog', { name: 'No overreach' })).toBeVisible()
  await page.waitForTimeout(600)
  await page.screenshot({ path: `docs/screenshots/${testInfo.project.name}/achievement-detail.png`, animations: 'disabled' })
})

/**
 * The badge art on one sheet per theme: every achievement in every state at 24, 40, 64 and 128
 * px, the three tier materials on each shape, and badges in place beside text
 * (src/test/badgeSheet, served by the dev server only while capturing).
 */
test('badge art', async ({ page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith('desktop'), 'The sheet is one wide page per theme; the shelf covers phones.')
  await page.setViewportSize({ width: 1600, height: 900 })
  await page.goto(BADGE_SHEET_URL)
  await expect(page.locator('[data-sheet="badges"] .badge-art').first()).toBeVisible()
  await page.screenshot({ path: `docs/screenshots/${testInfo.project.name}/badges.png`, fullPage: true, animations: 'disabled' })
})

test('analyze', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://adp-payroll-session.test today only.')
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toBeVisible()
  await expect(page.getByText('for checking a message.')).toBeVisible()
  await capture(page, 'analyze', testInfo.project.name)
})

test('error page', async ({ page }, testInfo) => {
  await signIn(page)
  await mockApi(page)
  // A page whose chunk is gone after a deploy shows the branded error page.
  await page.route(/\/assets\/HomePage-[\w-]+\.js$/, (route) => route.abort('failed'))
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: 'This page did not load properly' })).toBeVisible()
  await capture(page, 'page-error', testInfo.project.name)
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
