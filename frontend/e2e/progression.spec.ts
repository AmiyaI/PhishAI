// The learner's progression end to end, against the stateful fake API (learner.ts): a
// whole round from Home by keyboard, the summary with a level reached, resuming after a
// reload and on another device, an expired round, a round that must be prepared first,
// out of practice, a review and the analyzer's XP. axe runs at every state.
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { parse } from 'yaml'
import { deferred } from '../src/test/deferred.ts'
import { E2E_API_URL } from './env.ts'
import type { FakeLearner } from './learner.ts'
import { expectAccessible, expectHeaderContrastOverContent, expectNoHorizontalOverflow, json, learner, mockApi, respond, signIn } from './support.ts'

type Contract = { paths: Record<string, Record<string, { deprecated?: boolean }>> }

/** Matches the paths of the operations the contract marks deprecated, plus the retired trainer's other routes under /v1/scenarios. */
function deprecatedPaths(): RegExp[] {
  const contract = parse(readFileSync(new URL('../../api/openapi.yaml', import.meta.url), 'utf8')) as Contract
  const retired = Object.entries(contract.paths)
    .filter(([, operations]) => Object.values(operations).some((operation) => operation.deprecated === true))
    .map(([path]) => new RegExp(`^${path.replace(/\{[^}]+\}/g, '[^/]+')}$`))
  return [...retired, /^\/v1\/scenarios(\/|$)/]
}

/** What the site asked the API for that the contract has retired. Read from the log of every request, whatever answered it. */
function retiredCalls(fake: FakeLearner) {
  const retired = deprecatedPaths()
  return fake.calls.filter((call) => retired.some((pattern) => pattern.test(call.path)))
}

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

/** Follows a link of the app's header, from the menu on a phone, as a learner would (a client side navigation, so the cache stays). */
async function viaHeader(page: Page, name: 'Home' | 'Progress' | 'Review') {
  const bar = page.getByRole('navigation', { name: 'App' }).getByRole('link', { name, exact: true })
  if (await bar.isVisible()) {
    await bar.click()
    return
  }
  await page.getByRole('button', { name: 'Open menu' }).click()
  await page.getByRole('dialog', { name: 'Menu' }).getByRole('link', { name, exact: true }).click()
}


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
  // The level bar hands over to the new level, marked as new; the clean round is its pill (each earned thing once).
  await expect(summary.getByText('Level 4 · Observer', { exact: true })).toBeVisible()
  await expect(summary.getByText('New level', { exact: true })).toBeVisible()
  await expect(summary.getByRole('region', { name: 'XP' })).toContainText('First round today')
  await expect(summary.getByText('Clean round', { exact: true })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  expect(fake.calls.filter((call) => call.path.endsWith('/answer'))).toHaveLength(8)
  expect(retiredCalls(fake)).toEqual([])
  expect(fake.unrecognised).toEqual([])

  // Home now says so, from the server's own state: the new level, today counted, the streak at 5.
  await page.getByRole('link', { name: 'Home', exact: true }).last().click()
  await expect(page.getByRole('heading', { level: 1, name: 'Level 4 · Observer' })).toBeVisible()
  await expect(page.getByText('Today counts. Come back tomorrow to keep it going.')).toBeVisible()
  expect(fake.progression().streak).toMatchObject({ days: 5, longest: 6, status: 'done_today' })
  expect(fake.progression().totalXp).toBe(fake.totalXp)
  expect(fake.progression().openRound).toBeUndefined()
  // The round used up some of what the pool had for this learner.
  expect(fake.progression().practice.freshRoundsLeft).toBe(16)
})

test('the retired endpoints are seen, and an unknown route fails loudly', async ({ page }) => {
  const fake = await mockApi(page, { strict: false })
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: 'Level 3 · Observer' })).toBeVisible()
  expect(retiredCalls(fake)).toEqual([])
  // A call the site should not make, to a route nothing here serves: recorded before anything answers it.
  await page.evaluate((base) => fetch(`${base}/v1/me/progress`).then((response) => response.status), E2E_API_URL)
  expect(retiredCalls(fake).map((call) => call.path)).toEqual(['/v1/me/progress'])
  expect(fake.unrecognised.map((call) => call.path)).toEqual(['/v1/me/progress'])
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
  const card = page.getByRole('region', { name: 'There is no new round to start right now' })
  await expect(card.getByRole('link', { name: 'Review past misses' })).toBeVisible()
  await expect(card.getByRole('link', { name: 'Check a real message' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('out of practice says when the stories met before come back', async ({ page }) => {
  const at = new Date(Date.now() + 9 * 86_400_000).toISOString()
  await mockApi(page, { learner: learner({ practice: { status: 'out_of_practice', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 0, nextRevisitAt: at } }) })
  await page.goto('/app')
  const card = page.getByRole('region', { name: 'There is no new round to start right now' })
  await expect(card).toContainText('Stories you have met come back three weeks after you last saw them, each about another company. Your next round can start from')
  await expect(card).not.toContainText('when new messages are added')
  await expect(card.getByRole('link', { name: 'Check a real message' })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('the home caption says a round brings back stories met before, and each item says so once graded', async ({ page }) => {
  const fake = await mockApi(page, {
    learner: learner({ practice: { status: 'ready', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 0 }, revisits: { lastSeenOn: new Date(Date.now() - 23 * 86_400_000).toISOString().slice(0, 10), daysSinceSeen: 23 } }),
  })
  await page.goto('/app')
  await expect(page.getByText('No new round can be made for you now, so your rounds bring back stories you met at least three weeks ago, each about another company.', { exact: false })).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.getByRole('link', { name: 'Start a round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  // The round itself does not mark an item before its answer: the home caption already told the learner.
  await expect(page.getByText(/You met this story/)).toHaveCount(0)
  await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(0)] }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expect(page.getByText('You met this story about three weeks ago, about another company.')).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  expect(fake.unrecognised).toEqual([])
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

test('a right review whose answer was lost is repeated, and returns the result recorded', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'What the fake records does not depend on the look; one is enough.')
  let lost = true
  const fake = learner({ reviews: 2 })
  await mockApi(page, {
    learner: fake,
    reviewAnswer: async (route) => {
      const itemId = /\/v1\/me\/reviews\/([^/]+)\/answer/.exec(route.request().url())?.[1] ?? ''
      const { verdict } = route.request().postDataJSON() as { verdict: 'phishing' | 'legitimate' }
      const answer = fake.reviewAnswer(decodeURIComponent(itemId), verdict)
      // The server recorded the review and paid its XP; the answer never arrived.
      if (lost) {
        lost = false
        await route.abort('failed')
        return
      }
      await json(route, answer.body, answer.status)
    },
  })
  await page.goto('/app/review')
  const item = fake.reviews[0]
  const answer = fake.planned.find((planned) => planned.scenario.id === item?.scenario.id)?.stored.answer ?? 'phishing'
  const choose = () => page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: VERDICT_LABEL[answer] }).click()
  await choose()
  await expect(page.getByRole('alert')).toBeVisible()
  const paid = fake.totalXp
  await choose()
  // The repeat returns the recorded result, not a 404 for an item that left the list, and pays nothing more.
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeFocused()
  expect(fake.totalXp).toBe(paid)
  expect(fake.reviews).toHaveLength(1)
})

test('accuracy and the lean refresh after a round, from the server’s own counts', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'The counts do not depend on the look, and the pages are checked in every look elsewhere; one is enough.')
  const fake = await mockApi(page, { learner: learner({ start: 'new' }) })
  await page.goto('/app/progress')
  const channels = page.getByRole('region', { name: 'Accuracy by channel' })
  const lean = page.getByRole('region', { name: 'How your calls lean' })
  await expect(channels).toContainText('Not practised yet')
  await expect(lean).toContainText('Your lean shows once you have answered both phishing and real messages.')
  await expect(page.getByRole('region', { name: 'Red flags' })).toContainText('Red flags show up here after your first round.')

  // A round with one real message flagged as phishing, so the lean has something to say.
  await viaHeader(page, 'Home')
  await page.getByRole('link', { name: 'Start your first round' }).click()
  const flagged = fake.planned.findIndex((planned) => planned.stored.answer === 'legitimate')
  for (let index = 0; index < 8; index++) {
    await expect(page.getByRole('heading', { level: 1, name: `Message ${String(index + 1)} of 8` })).toBeVisible()
    const verdict = index === flagged ? 'phishing' : fake.answerOf(index)
    await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: VERDICT_LABEL[verdict] }).click()
    await page.getByRole('button', { name: index === 7 ? 'See your results' : 'Next message' }).click()
  }
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeVisible()

  const stats = fake.progression()
  expect(stats.calibration).toMatchObject({ falseAlarms: 1, misses: 0 })
  expect(stats.byChannel.email.answered + stats.byChannel.voice.answered + stats.byChannel.web.answered).toBe(8)
  await viaHeader(page, 'Progress')
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
  for (const channel of ['email', 'voice', 'web'] as const) {
    const { answered, correct } = stats.byChannel[channel]
    if (answered > 0) await expect(channels).toContainText(`${String(correct)} of ${String(answered)} right`)
  }
  await expect(lean).toContainText('Based on your last 8 answers.')
  await expect(lean).toContainText(`${String(Math.round((stats.calibration.hitRate ?? 0) * 100))}%`)
  await expect(page.getByRole('region', { name: 'Red flags' })).toContainText('The ones you miss most come first.')
  // Home's card reads the same refreshed lean.
  await viaHeader(page, 'Home')
  const homeLean = page.getByRole('region', { name: 'How your calls lean' })
  await expect(homeLean).toContainText(/Phishing caught: \d+ of \d+/)
  await expectAccessible(page)
})

test('a later visit whose read fails offers no start, on Home or the round, only a retry', async ({ page }) => {
  let failing = false
  const fake = learner()
  await mockApi(page, {
    learner: fake,
    progression: (route) => (failing ? respond(route, { status: 503, body: { code: 'service_unavailable' } }) : respond(route, { status: 200, body: fake.progression() })),
    currentRound: (route) =>
      failing ? respond(route, { status: 503, body: { code: 'service_unavailable' } }) : respond(route, fake.round ? { status: 200, body: fake.round } : { status: 404, body: { code: 'not_found' } }),
  })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'No round in progress' })).toBeVisible()
  await viaHeader(page, 'Home')
  await expect(page.getByRole('link', { name: 'Start a round' })).toBeVisible()

  // Both reads now fail, while the cache still says nothing is open.
  failing = true
  await viaHeader(page, 'Progress')
  await viaHeader(page, 'Home')
  const next = page.getByRole('region', { name: 'Your next round' })
  await expect(next.getByRole('alert')).toBeVisible()
  await expect(page.getByRole('link', { name: /Start/ })).toHaveCount(0)
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)

  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Your round did not load' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Start/ })).toHaveCount(0)
  await expectAccessible(page)
  expect(fake.calls.filter((call) => call.method === 'POST' && call.path === '/v1/rounds')).toEqual([])

  failing = false
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'No round in progress' })).toBeVisible()
})

test('the fake answers a repeated right review with the result it recorded, as the contract says', () => {
  test.skip(test.info().project.name !== 'desktop-light', 'No page: one project is enough.')
  const fake = learner({ reviews: 1 })
  const item = fake.reviews[0]
  const planned = fake.planned.find((candidate) => candidate.scenario.id === item?.scenario.id)
  if (!item || !planned) throw new Error('No review item.')
  const first = fake.reviewAnswer(item.scenario.id, planned.stored.answer)
  const paid = fake.totalXp
  const again = fake.reviewAnswer(item.scenario.id, planned.stored.answer)
  expect(again.status).toBe(200)
  expect(again.body).toMatchObject({ correct: true, xpAwarded: (first.body as { xpAwarded: number }).xpAwarded })
  expect(fake.totalXp).toBe(paid)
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

test('a completion whose answer was lost is repeated, and returns the summary recorded', async ({ page }) => {
  let lost = true
  const fake = learner({ openAnswered: 8 })
  await mockApi(page, {
    learner: fake,
    complete: async (route) => {
      const roundId = /\/v1\/rounds\/([^/]+)\/completion/.exec(route.request().url())?.[1] ?? ''
      const answer = fake.complete(roundId)
      // The server closed the round; the answer never arrived.
      if (lost) {
        lost = false
        await route.abort('failed')
        return
      }
      await json(route, answer.body, answer.status)
    },
  })
  await page.goto('/app/round')
  await page.getByRole('button', { name: 'See your results' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('button', { name: 'See your results' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeFocused()
  // One round closed once: its XP was paid once, and the repeat returned the same record.
  expect(fake.summaries.size).toBe(1)
  expect(fake.progression().totalXp).toBe(fake.summaries.values().next().value?.totalXp)
})

/**
 * Home's start, whose first answer is lost on the way back, then Try again. `recorded` is when
 * the server recorded that first start: at once, only after the retry's read answered (the
 * request was slow to arrive), or never. Returns the ids sent and the status of each answer.
 */
async function lostStartRetried(page: Page, recorded: 'at once' | 'after the retry read' | 'never') {
  let lost = true
  let late: string | null = null
  const statuses: number[] = []
  const fake = learner()
  await mockApi(page, {
    learner: fake,
    start: async (route) => {
      const { roundId } = route.request().postDataJSON() as { roundId: string }
      if (lost) {
        lost = false
        if (recorded === 'at once') fake.start(roundId)
        if (recorded === 'after the retry read') late = roundId
        await route.abort('failed')
        return
      }
      // The first start reaches the server now, after the retry's read saw no round.
      if (late !== null) fake.start(late)
      late = null
      const answer = fake.start(roundId)
      statuses.push(answer.status)
      await json(route, answer.body, answer.status)
    },
  })
  await page.goto('/app')
  await page.getByRole('link', { name: 'Start a round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'No round in progress' })).toBeVisible()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('button', { name: 'Try again' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeFocused()
  const starts = fake.calls.filter((call) => call.method === 'POST' && call.path === '/v1/rounds').map((call) => (call.body as { roundId: string }).roundId)
  // One round on the server, and none closed for another: nothing abandoned.
  expect(fake.served.size).toBe(1)
  expect(fake.summaries.size).toBe(0)
  return { starts, statuses }
}

test('a start whose answer was lost after it started finds that round on the retry, by reading before starting again', async ({ page }) => {
  // The retry reads the round first: it is open, so it is resumed and no second start is sent.
  expect((await lostStartRetried(page, 'at once')).starts).toHaveLength(1)
})

test('a start whose answer was lost before it started is retried with the same id', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'The id sent does not depend on the look; the case above runs in every look.')
  const { starts, statuses } = await lostStartRetried(page, 'never')
  expect(starts).toHaveLength(2)
  expect(starts[1]).toBe(starts[0])
  expect(statuses).toEqual([201])
})

test('a lost start recorded only after the retry read is replayed by the retry’s same id, not abandoned', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-light', 'The id sent does not depend on the look; the first case runs in every look.')
  const { starts, statuses } = await lostStartRetried(page, 'after the retry read')
  expect(starts).toHaveLength(2)
  expect(starts[1]).toBe(starts[0])
  // The server already held a round for that id: the retry replayed it (200), it did not start another.
  expect(statuses).toEqual([200])
})

test('an answer after the round expired is refused, and nothing is recorded', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 2 }) })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 3 of 8' })).toBeVisible()
  const xp = fake.totalXp
  // The round runs out on the server while the page still shows it open.
  fake.expire()
  await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(2)] }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'This round timed out' })).toBeFocused()
  await expect(page.getByText(/You answered 2 of 8, and those answers kept their XP\./)).toBeVisible()
  expect(fake.totalXp).toBe(xp)
  expect(fake.round?.items[2]?.result).toBeUndefined()
  await expectAccessible(page)
})

test('an answer already recorded on another device is kept, and pays nothing twice', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 0 }) })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible()
  const right = fake.answerOf(0)
  const wrong = right === 'phishing' ? 'legitimate' : 'phishing'
  // The other device got there first, with the right answer.
  const firstId = fake.round?.items[0]?.scenario.id ?? ''
  fake.answer(fake.round?.id ?? '', firstId, right)
  const xp = fake.totalXp
  await page.getByRole('button', { name: VERDICT_LABEL[wrong] }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeFocused()
  await expect(page.getByText('You already answered this scenario. Only your first answer counts')).toBeVisible()
  expect(fake.totalXp).toBe(xp)
})

test('a second round the same day earns the round bonus but not another streak day', async ({ page }) => {
  const fake = learner()
  // The first round of the day was played on another device.
  fake.start('round-played-earlier')
  for (let index = 0; index < 8; index++) fake.answer('round-played-earlier', fake.planned[index]?.scenario.id ?? '', fake.answerOf(index))
  fake.complete('round-played-earlier')
  expect(fake.progression().streak).toMatchObject({ days: 5, status: 'done_today' })
  await mockApi(page, { learner: fake })
  await page.goto('/app')
  await page.getByRole('link', { name: 'Start a round' }).click()
  for (let index = 0; index < 8; index++) {
    await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(index)] }).click()
    await page.getByRole('button', { name: index === 7 ? 'See your results' : 'Next message' }).click()
  }
  const summary = page.getByRole('region', { name: 'Round complete' })
  await expect(summary).toBeVisible()
  await expect(summary.getByRole('region', { name: 'XP' })).toContainText('Round finished')
  await expect(summary.getByRole('region', { name: 'XP' })).not.toContainText('First round today')
  expect(fake.progression().streak.days).toBe(5)
})

test('preparing stops on the daily limit when the fills were used up elsewhere, and starts nothing', async ({ page }) => {
  const fake = learner({ practice: { status: 'preparing', itemsNeeded: 2, fillsAvailable: 2, freshRoundsLeft: 17 } })
  await mockApi(page, {
    learner: fake,
    // Another tab used the last fills after this page read its allowance: the fill is refused as the contract says.
    fill: async (route) => {
      fake.practice = { ...fake.practice, fillsAvailable: 0 }
      await respond(route, fake.fill())
    },
  })
  await page.goto('/app')
  await page.getByRole('region', { name: 'Your next round needs a moment' }).getByRole('link', { name: 'Prepare my round' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Your round is not ready yet' })).toBeFocused()
  await expect(page.getByRole('alert')).toContainText('Today’s limit for writing new messages is reached.')
  // No misses to review, so only what can be done is offered.
  await expect(page.getByRole('link', { name: 'Check a real message' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Review past misses' })).toHaveCount(0)
  await expectAccessible(page)
  expect(fake.practice.itemsNeeded).toBe(2)
  expect(fake.calls.filter((call) => call.path === '/v1/practice-pool/items')).toHaveLength(1)
  expect(fake.served.size).toBe(0)
})

test('the fake refuses a fill with none left, as the contract says', () => {
  const fake = learner({ practice: { status: 'preparing', itemsNeeded: 2, fillsAvailable: 0, freshRoundsLeft: 17 } })
  expect(fake.fill()).toMatchObject({ status: 429, body: { code: 'quota_exceeded' }, quota: { kind: 'pool' } })
  expect(fake.practice.itemsNeeded).toBe(2)
})

test('preparing waits out a busy answer for its Retry-After, then carries on', async ({ page }) => {
  const fake = learner({ practice: { status: 'preparing', itemsNeeded: 1, fillsAvailable: 4, freshRoundsLeft: 17 }, busyFills: 1 })
  await mockApi(page, { learner: fake })
  await page.goto('/app')
  await page.getByRole('link', { name: 'Prepare my round' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'ready' })).toContainText('PhishAI is busy', { timeout: 10_000 })
  await expect(page.getByRole('heading', { level: 1, name: 'Message 1 of 8' })).toBeVisible({ timeout: 15_000 })
  expect(fake.calls.filter((call) => call.path === '/v1/practice-pool/items')).toHaveLength(2)
})

test('Home reflects the XP a check earned, from the server’s own state', async ({ page }) => {
  const fake = await mockApi(page)
  await page.goto('/app/analyze')
  await page.getByLabel('Message or link').fill('Your payroll account is locked. Sign in at https://adp-payroll-session.test today only.')
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect(page.getByRole('region', { name: 'Likely phishing' })).toContainText('+10 XP for checking a message.')
  expect(fake.progression().totalXp).toBe(272)
  expect(fake.progression().today.analysisXpLeft).toBe(1)
})

// Message 4 is a Spotify receipt: a light email, which the dark theme's translucent header sat over and failed contrast on.
test('the header keeps its contrast over a light simulated message, in either theme', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 3 }) })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()
  await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(3)] }).click()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeVisible()
  await expectHeaderContrastOverContent(page)
})

test('a finished round is offered as finished, never as timed out, and its summary survives a reload', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 8, expired: true }) })
  await page.goto('/app')
  // Every item was answered before the round ran out: the server counted it.
  const card = page.getByRole('region', { name: 'Your round is finished' })
  await expect(card).toContainText('All 8 answered. See what it earned.')
  await expect(page.getByRole('region', { name: 'Your last round timed out' })).toHaveCount(0)
  await expectAccessible(page)
  await card.getByRole('link', { name: 'See your results' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'All 8 answered' })).toBeFocused()
  await page.getByRole('button', { name: 'See your results' }).click()
  const summary = page.getByRole('region', { name: 'Round complete' })
  await expect(summary).toContainText('First round today')
  expect(fake.summaries.size).toBe(1)
  // No round was started over it.
  expect(fake.calls.filter((call) => call.method === 'POST' && call.path === '/v1/rounds')).toEqual([])

  // After a reload nothing is open, and the summary is drawn again from the recorded completion.
  await page.reload()
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeFocused()
  await expect(summary).toContainText('First round today')
  expect(fake.summaries.size).toBe(1)
  expect(fake.calls.filter((call) => call.path.endsWith('/completion'))).toHaveLength(2)

  // Leaving it for Home ends it: the next visit to the round page offers a new round.
  await page.getByRole('link', { name: 'Home', exact: true }).last().click()
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: 'No round in progress' })).toBeVisible()
})

test('the next step is in view with the score on the summary, on a phone and on a laptop', async ({ page }) => {
  const fake = await mockApi(page, { learner: learner({ openAnswered: 7 }) })
  await page.goto('/app/round')
  await page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(7)] }).click()
  await page.getByRole('button', { name: 'See your results' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeVisible()
  for (const size of [{ width: 390, height: 844 }, { width: 1366, height: 657 }]) {
    await page.setViewportSize(size)
    await page.evaluate(() => {
      window.scrollTo({ top: 0, behavior: 'instant' })
    })
    for (const target of [page.getByRole('heading', { level: 1, name: 'Round complete' }), page.getByText('earned this round', { exact: true }), page.getByRole('button', { name: 'Next round' })]) {
      const box = await target.boundingBox()
      expect(box, `${size.width}x${size.height}`).not.toBeNull()
      expect((box?.y ?? 0) + (box?.height ?? 0), `${size.width}x${size.height} bottom edge`).toBeLessThanOrEqual(size.height)
    }
    await expectNoHorizontalOverflow(page)
    await expectAccessible(page)
  }
})

test('keyboard focus is never lost: playing a call, grading an answer, and changing page', async ({ page }) => {
  const hold = deferred()
  const fake = learner({ openAnswered: 1 })
  await mockApi(page, {
    learner: fake,
    answer: async (route) => {
      await hold.promise
      const [, , , roundId, , itemId] = new URL(route.request().url()).pathname.split('/')
      const { verdict } = route.request().postDataJSON() as { verdict: 'phishing' | 'legitimate' }
      await respond(route, fake.answer(roundId ?? '', itemId ?? '', verdict))
    },
  })
  await page.goto('/app/round')
  // Message 2 is a call: its recording is fetched on request, and the button that asked is replaced by the player.
  await expect(page.getByRole('heading', { level: 1, name: 'Message 2 of 8' })).toBeFocused()
  await page.getByRole('button', { name: 'Play the call' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('group', { name: 'Call recording' })).toBeFocused()

  // The chosen answer keeps focus while the server grades it.
  const answer = page.getByRole('button', { name: VERDICT_LABEL[fake.answerOf(1)] })
  await answer.focus()
  await page.keyboard.press('Enter')
  await expect(answer).toHaveAttribute('aria-busy', 'true')
  await expect(answer).toBeFocused()
  hold.release()
  await expect(page.getByRole('heading', { name: 'Correct' })).toBeFocused()

  // Leaving by a link: the new page's heading takes focus.
  await page.getByRole('link', { name: 'Save and leave' }).click()
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d/ })).toBeFocused()
  await page.getByRole('link', { name: 'See all achievements' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeFocused()
  // And the page is at the place the link named: focusing the heading did not scroll away from it.
  await expect(page.getByRole('region', { name: 'Achievements' })).toBeInViewport()
  await page.waitForTimeout(500)
  await expect(page.getByRole('region', { name: 'Achievements' })).toBeInViewport()
})
