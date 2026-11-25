// The learner's progression end to end, against the stateful fake API (learner.ts): a
// whole round from Home by keyboard, the summary with a level reached, resuming after a
// reload and on another device, an expired round, a round that must be prepared first,
// out of practice, a review and the analyzer's XP. axe runs at every state.
import { expect, test, type Page } from '@playwright/test'
import { deferred } from '../src/test/deferred.ts'
import { expectAccessible, expectNoHorizontalOverflow, json, learner, mockApi, signIn } from './support.ts'

test.beforeEach(async ({ page }) => {
  await signIn(page)
  // The one time note about fresh progress is covered by unit tests; keep it out of these screens.
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-rounds-note', 'seen')
  })
})

/** Presses Tab until the focused element is the control with this accessible name, as a keyboard user would. */
async function tabTo(page: Page, name: string, role: 'button' | 'link' = 'button') {
  const target = page.getByRole(role, { name, exact: true })
  for (let presses = 0; presses < 25; presses++) {
    await page.keyboard.press('Tab')
    if (await target.evaluate((element) => element === document.activeElement).catch(() => false)) return
  }
  throw new Error(`Tab never reached the ${role} ${name}`)
}

const VERDICT_LABEL = { phishing: 'Phishing', legitimate: 'Legitimate' } as const

test('a whole round from Home by keyboard, to a summary with a level reached', async ({ page }) => {
  const fake = await mockApi(page)
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)

  await page.getByRole('link', { name: 'Start a round' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)

  for (let index = 0; index < 8; index++) {
    await expect(page.getByRole('heading', { level: 1, name: `Message ${String(index + 1)} of 8` })).toBeVisible()
    await tabTo(page, VERDICT_LABEL[fake.answerOf(index)])
    await page.keyboard.press('Enter')
    // The outcome takes focus, so it is heard first.
    await expect(page.getByRole('heading', { name: 'Correct' })).toBeFocused()
    if (index === 0) {
      await expect(page.locator('article mark').first()).toBeVisible()
      await expectAccessible(page)
      await expectNoHorizontalOverflow(page)
    }
    await tabTo(page, index === 7 ? 'See your results' : 'Next message')
    await page.keyboard.press('Enter')
  }

  const summary = page.getByRole('region', { name: 'Round complete' })
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeFocused()
  await expect(summary).toContainText('8 of 8')
  // 262 XP before; level 4 starts at 300.
  await expect(summary.getByRole('note', { name: 'Level reached' })).toContainText('Level 4 reached')
  await expect(summary.getByRole('region', { name: 'XP' })).toContainText('First round today')
  await expect(summary.getByRole('region', { name: 'Achievements earned' })).toContainText('Clean round')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  expect(fake.calls.filter((call) => call.path.endsWith('/answer'))).toHaveLength(8)
  expect(fake.calls.filter((call) => call.path.startsWith('/v1/scenarios') || call.path === '/v1/me/progress')).toEqual([])

  // Home now says so: the new level and today counted.
  await page.getByRole('link', { name: 'Home', exact: true }).last().click()
  await expect(page.getByRole('heading', { level: 1, name: 'Level 4 · Observer' })).toBeVisible()
})

test('the summary is complete with animations paused, and nothing waits on motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const fake = await mockApi(page, { learner: learner({ openAnswered: 7 }) })
  await page.goto('/app/round')
  await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(7)] }).click()
  await page.getByRole('button', { name: 'See your results' }).click()
  const summary = page.getByRole('region', { name: 'Round complete' })
  await expect(summary).toBeVisible()
  // Every part is at its final place and fully opaque at once.
  const running = await page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)
  expect(running).toBe(0)
  for (const part of await summary.locator('.moment-rise').all()) {
    expect(await part.evaluate((element) => getComputedStyle(element).opacity)).toBe('1')
  }
  await expect(page.getByRole('button', { name: 'Next round' })).toBeEnabled()
})

test('an open round survives a reload and another device', async ({ page, browser }) => {
  const fake = await mockApi(page)
  await page.goto('/app')
  await page.getByRole('link', { name: 'Start a round' }).click()
  for (let index = 0; index < 3; index++) {
    await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(index)] }).click()
    await page.getByRole('button', { name: 'Next message' }).click()
  }
  await expect(page.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()
  expect(fake.calls.filter((call) => call.method === 'POST' && call.path === '/v1/rounds')).toHaveLength(1)

  // A second browser for the same learner (the same server state): Home offers to resume, and resuming lands on the same message.
  const other = await browser.newContext()
  const second = await other.newPage()
  await signIn(second)
  await mockApi(second, { learner: fake })
  await second.goto('/app')
  const resume = second.getByRole('region', { name: 'Your round is waiting' })
  await expect(resume).toContainText('3 of 8 answered')
  await expectAccessible(second)
  await resume.getByRole('link', { name: 'Resume round' }).click()
  await expect(second.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()
  await other.close()
})

test('an expired round is explained, and a new one starts from it', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 2, expired: true }) })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'This round timed out' })).toBeVisible()
  await expect(page.getByText(/You answered 2 of 8, and those answers kept their XP\./)).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)

  await page.goto('/app')
  const card = page.getByRole('region', { name: 'Your last round timed out' })
  await card.getByRole('link', { name: 'Start a new round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  expect(fake.round?.status).toBe('open')
})

test('a round that must be prepared shows honest progress, then starts by itself', async ({ page }) => {
  const hold = deferred()
  const fake = learner({ practice: { status: 'preparing', itemsNeeded: 2, fillsAvailable: 4, freshRoundsLeft: 17 } })
  let fills = 0
  await mockApi(page, {
    learner: fake,
    fill: async (route) => {
      fills += 1
      if (fills === 1) await hold.promise
      const answer = fake.fill()
      await json(route, answer.body, answer.status)
    },
  })
  await page.goto('/app')
  const card = page.getByRole('region', { name: 'Your next round needs a moment' })
  await expect(card).toContainText('2 new messages need to be written for you first.')
  await card.getByRole('link', { name: 'Prepare my round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Preparing your round' })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'ready' })).toHaveText('0 of 2 ready. Writing the next one.')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  hold.release()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  expect(fills).toBe(2)
})

test('out of practice is its own calm state, with what still earns XP', async ({ page }) => {
  await mockApi(page, { learner: learner({ practice: { status: 'out_of_practice', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 0 }, reviews: 1 }) })
  await page.goto('/app')
  const card = page.getByRole('region', { name: 'You have seen every message we have for now' })
  await expect(card.getByRole('link', { name: 'Review past misses' })).toBeVisible()
  await expect(card.getByRole('link', { name: 'Check a real message' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a brand new learner starts at level 1 with a composed home', async ({ page }) => {
  await mockApi(page, { learner: learner({ start: 'new' }) })
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: 'Level 1 · Trainee' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Start your first round' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a review earns XP for a right answer and leaves the list', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ reviews: 2 }) })
  await page.goto('/app/review')
  await expect(page.getByRole('heading', { level: 1, name: 'Review' })).toBeVisible()
  await expect(page.getByRole('article')).toBeVisible()
  await expectAccessible(page)
  const item = fake.reviews[0]
  const answer = fake.planned.find((planned) => planned.scenario.id === item?.scenario.id)?.stored.answer ?? 'phishing'
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: VERDICT_LABEL[answer] }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeFocused()
  await expect(page.getByText('+5 XP', { exact: true })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  expect(fake.reviews).toHaveLength(1)
})

test('the analyzer shows the XP a check earned, out of the way of the verdict', async ({ page }) => {
  await mockApi(page)
  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://adp-payroll-session.test today only.')
  await page.getByRole('button', { name: 'Check it' }).click()
  const result = page.getByRole('region', { name: 'Likely phishing' })
  await expect(result).toBeVisible()
  await expect(result).toContainText('+10 XP for checking a message.')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})
