// The reward moments end to end (src/reward, design rules B4 and B7), in all four looks: the
// right answer's tick, the miss without light, the "Hard" tag and the hard catch, a run of
// three, and the round summary as the peak. Each is checked for what it says, that it ends
// within its ladder step's time, that nothing waits on it, that reduced motion shows the same
// words at their final state, and with axe.
import { expect, test, type Page } from '@playwright/test'
import { LADDER, type Step } from '../src/reward/ladder.ts'
import { HARD_ROUND_ITEMS } from './learner.ts'
import { expectAccessible, expectHeaderContrastOverContent, expectNoHorizontalOverflow, learner, mockApi, signIn } from './support.ts'

const VERDICT = { phishing: 'Phishing', legitimate: 'Legitimate' } as const

test.beforeEach(async ({ page }) => {
  await signIn(page)
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-rounds-note', 'seen')
  })
})

async function openRound(page: Page, answered: number, items?: readonly string[]) {
  const fake = learner({ openAnswered: answered }, items)
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await expect(page.getByRole('heading', { level: 1, name: `Message ${String(answered + 1)} of 8` })).toBeVisible()
  return fake
}

async function answer(page: Page, verdict: 'phishing' | 'legitimate') {
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: VERDICT[verdict] }).click()
}

/**
 * Every animation the browser resolved inside `root` (elements and their ::before and ::after),
 * from the moment's first frame: how many, and when the last one ends (its delay plus its
 * duration, in ms). Read from the computed styles, so it holds however busy the machine is.
 */
function declaredSequence(page: Page, root: string) {
  return page.evaluate((selector) => {
    const ms = (value: string) => (value.endsWith('ms') ? Number.parseFloat(value) : Number.parseFloat(value) * 1000)
    let count = 0
    let end = 0
    for (const scope of document.querySelectorAll(selector)) {
      for (const element of [scope, ...scope.querySelectorAll('*')]) {
        for (const pseudo of [null, '::before', '::after']) {
          const style = getComputedStyle(element, pseudo)
          if (pseudo !== null && style.content === 'none') continue
          const names = style.animationName.split(',').map((name) => name.trim())
          if (names.every((name) => name === 'none')) continue
          const durations = style.animationDuration.split(',').map((value) => ms(value.trim()))
          const delays = style.animationDelay.split(',').map((value) => ms(value.trim()))
          names.forEach((name, index) => {
            if (name === 'none') return
            count += 1
            end = Math.max(end, (delays[index % delays.length] ?? 0) + (durations[index % durations.length] ?? 0))
          })
        }
      }
    }
    return { count, end }
  }, root)
}

/** The moment's whole sequence ends within its step's total, measured from its first frame. */
async function expectWithinStep(page: Page, root: string, step: Step) {
  const { count, end } = await declaredSequence(page, root)
  expect(count, `${root} animates`).toBeGreaterThan(0)
  expect(end, `${root} at ${step}`).toBeLessThanOrEqual(LADDER[step].motion.total)
}

test('a right answer ticks: the XP rises into the counter and its segment lights, within the tick’s time', async ({ page }) => {
  const fake = await openRound(page, 0)
  const bar = page.locator('.moment-bar')
  await expect(bar).toHaveAttribute('data-phase', 'deciding')
  await answer(page, fake.answerOf(0))
  await expect(page.getByRole('heading', { level: 2, name: 'Correct' })).toBeFocused()
  await expect(bar).toHaveAttribute('data-phase', 'result')
  await expect(page.locator('.moment-answer')).toHaveAttribute('data-step', 'tick')
  await expectWithinStep(page, '.moment-bar', 'tick')
  await expectWithinStep(page, '.moment-answer', 'tick')
  // The counter ends on what the API paid, and says it in words for assistive technology.
  await expect(bar).toContainText('10 XP')
  await expect(bar.getByText('10 XP earned in this round so far')).toBeAttached()
  await expect(bar.locator('[data-state="right"]')).toHaveCount(1)
  // The way on works at once.
  await expect(page.getByRole('button', { name: 'Next message' })).toBeEnabled()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a miss meets no light and no red: what it was, the explanation first, a hollow segment', async ({ page }) => {
  const fake = await openRound(page, 0)
  await answer(page, fake.answerOf(0) === 'phishing' ? 'legitimate' : 'phishing')
  const outcome = page.getByRole('region', { name: 'Not quite' })
  await expect(outcome).toBeVisible()
  await expect(outcome).toContainText('This one was phishing. Its warning signs are marked in the message.')
  await expect(page.locator('.moment-answer')).toHaveAttribute('data-step', 'steady')
  await expect(page.locator('.moment-answer-light')).toHaveCount(0)
  await expect(page.locator('.moment-bar [data-state="missed"]')).toHaveCount(1)
  // The warning signs are marked in the message itself.
  await expect(page.locator('article mark').first()).toBeVisible()
  await expectWithinStep(page, '.moment-answer', 'steady')
  await expectAccessible(page)
})

test('a hard item is tagged before the answer, and a hard catch leads its feedback with one glint', async ({ page }) => {
  const fake = await openRound(page, 2, HARD_ROUND_ITEMS)
  await expect(page.getByText('Hard', { exact: true })).toBeVisible()
  await expectAccessible(page)
  await answer(page, fake.answerOf(2))
  await expect(page.getByText('Hard one. You caught it.', { exact: true })).toBeVisible()
  await expect(page.locator('.moment-answer')).toHaveAttribute('data-step', 'glint')
  await expectWithinStep(page, '.moment-bar', 'glint')
  await expectWithinStep(page, '.moment-answer', 'glint')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('three right in a row gains its label beside the counter, from this round alone', async ({ page }) => {
  const fake = await openRound(page, 2)
  await answer(page, fake.answerOf(2))
  const bar = page.locator('.moment-bar')
  await expect(bar.getByText('3 in a row', { exact: true })).toBeVisible()
  await expect(bar.locator('[data-run]')).toHaveCount(3)
  await expectAccessible(page)
  // The next message is read in a flat, still screen: no label, no light.
  await page.getByRole('button', { name: 'Next message' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Message 4 of 8' })).toBeVisible()
  await expect(bar).toHaveAttribute('data-phase', 'deciding')
  await expect(bar.getByText('3 in a row')).toHaveCount(0)
})

test('the round bar stays in view under the site header while a long message scrolls, and keeps its contrast over it', async ({ page }) => {
  const fake = await openRound(page, 2)
  await answer(page, fake.answerOf(2))
  await expect(page.locator('.moment-bar').getByText('3 in a row', { exact: true })).toBeVisible()
  await page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
  })
  const box = await page.locator('.moment-bar').boundingBox()
  expect(box?.y ?? -1).toBeGreaterThanOrEqual(0)
  expect((box?.y ?? 0) + (box?.height ?? 0)).toBeLessThanOrEqual(200)
  // Measured once the answer's moment has played: a label still fading in is not its resting contrast.
  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  await expectHeaderContrastOverContent(page, '.moment-bar')
})

test('the summary is the peak: it counts up, fills the level, reveals the level last, within the glow’s time, and never waits', async ({ page }) => {
  const fake = await openRound(page, 7)
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeFocused()
  await expect(stage).toHaveAttribute('data-step', 'glow')
  // Next round works from the first frame: visible, enabled, not waiting on an entrance.
  const next = page.getByRole('button', { name: 'Next round' })
  await expect(next).toBeEnabled()
  expect(await next.evaluate((element) => getComputedStyle(element).opacity)).toBe('1')
  await expectWithinStep(page, '.moment-stage', 'glow')
  // 262 XP before; level 4 starts at 300: the bar fills, empties at the new level and fills again.
  await expect(stage).toHaveAttribute('data-wraps', '')
  await expect(stage.getByRole('note', { name: 'Level reached' })).toContainText('Level 4 reached.')
  await expect(stage).toContainText('Also earned: Clean round.')
  await expect(stage.getByText('earned this round')).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('any key shows the whole summary at once', async ({ page }) => {
  const fake = await openRound(page, 7)
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toBeVisible()
  await page.keyboard.press('Shift')
  await expect(stage).toHaveAttribute('data-motion', 'still')
  expect(await page.evaluate(() => document.querySelectorAll('.moment-stage *').length)).toBeGreaterThan(0)
  expect(await page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  await expect(stage).toContainText(`+${String(fake.summaries.values().next().value?.xp.total ?? 0)} XP`)
})

test('a new title refracts, within the refraction’s time', async ({ page }) => {
  const fake = learner({ openAnswered: 7, totalXp: 430 })
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toHaveAttribute('data-step', 'refraction')
  await expect(stage.getByRole('note', { name: 'Level reached' })).toContainText('New title: Analyst.')
  await expectWithinStep(page, '.moment-stage', 'refraction')
  await expectAccessible(page)
})

test('reduced motion: the same words, every moment at its final state at once', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const fake = await openRound(page, 2, HARD_ROUND_ITEMS)
  await answer(page, fake.answerOf(2))
  await expect(page.getByText('Hard one. You caught it.', { exact: true })).toBeVisible()
  await expect(page.locator('.moment-bar').getByText('3 in a row', { exact: true })).toBeVisible()
  const running = () => page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)
  expect(await running()).toBe(0)
  // The counter shows the final number with no count up.
  await expect(page.locator('.moment-bar')).toContainText(`${String(fake.totalXp - fake.xpAtOpen)} XP`)
})
