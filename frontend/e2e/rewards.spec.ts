// The reward moments end to end (src/reward, design rules B4 and B7), in all four looks: the
// right answer's tick, the miss without light, the "Hard" tag once answered and the hard catch, a run of
// three, and the round summary as the peak. Each is checked for what it says, that it ends
// within its ladder step's time, that nothing waits on it, that reduced motion shows the same
// words at their final state, and with axe.
import { expect, test, type Page } from '@playwright/test'
import { LADDER, type Step } from '../src/reward/ladder.ts'
import { HARD_ROUND_ITEMS } from './learner.ts'
import { soundKeys } from '../src/reward/sound/soundStore.ts'
import { DANA, expectAccessible, expectHeaderContrastOverContent, expectNoHorizontalOverflow, learner, mockApi, signIn } from './support.ts'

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

test('a hard item is tagged only once answered, and a hard catch leads its feedback with one glint', async ({ page }) => {
  const fake = await openRound(page, 2, HARD_ROUND_ITEMS)
  // Nothing before the answer says how hard the item is (docs/progression.md, Rounds).
  await expect(page.getByRole('heading', { level: 1, name: 'Message 3 of 8' })).toBeFocused()
  await expect(page.getByText('Hard', { exact: true })).toHaveCount(0)
  await expectAccessible(page)
  await answer(page, fake.answerOf(2))
  await expect(page.getByText('Hard one. You caught it.', { exact: true })).toBeVisible()
  // Then said as words in the message's heading.
  // (Browsers set the tag apart with a space before its comma; the words are the same.)
  await expect(page.getByText('Hard', { exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: /^Message 3 of 8 ?, Hard$/ })).toBeVisible()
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
  // 262 XP before; level 4 starts at 300: the bar fills, glints, hands over to the new level and fills again. That is a plain level's moment: no card.
  await expect(stage).toHaveAttribute('data-wraps', '')
  await expect(stage).toHaveAttribute('data-light', '')
  await expect(stage.getByText('Level 4 · Observer', { exact: true })).toBeVisible()
  await expect(stage.getByText('New level', { exact: true })).toBeVisible()
  await expect(stage.getByRole('note')).toHaveCount(0)
  // Each earned thing once: the clean round is its pill, never also its achievement.
  await expect(stage.getByText(/Clean round/)).toHaveCount(1)
  await expect(stage.getByRole('region', { name: 'Also earned' })).toHaveCount(0)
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
  await expect(stage.getByRole('note', { name: 'New title' })).toContainText('New title: Analyst.')
  await expect(stage.getByText(/Analyst/)).toHaveCount(1)
  await expectWithinStep(page, '.moment-stage', 'refraction')
  await expectAccessible(page)
})

/** How opaque `selector` is drawn with every animation in the summary held at its first frame (its own opacity and its ancestors' within the stage). */
function opacityAtFirstFrame(page: Page, selector: string) {
  return page.evaluate((target) => {
    const stage = document.querySelector('.moment-stage')
    for (const animation of stage?.getAnimations({ subtree: true }) ?? []) {
      animation.pause()
      animation.currentTime = 0
    }
    let element = document.querySelector(target)
    if (!element) throw new Error(`No ${target}`)
    let opacity = 1
    while (element && element !== stage?.parentElement) {
      opacity *= Number.parseFloat(getComputedStyle(element).opacity)
      element = element.parentElement
    }
    return opacity
  }, selector)
}

test('the summary says something from its first frame: the heading, the score and the level, and a new title’s mark only with its words', async ({ page }) => {
  const fake = learner({ openAnswered: 7, totalXp: 430 })
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toHaveAttribute('data-step', 'refraction')
  // Held at the first frame (also while the page settles): the heading and the score are already there, whole.
  expect(await opacityAtFirstFrame(page, '#summary-heading')).toBe(1)
  expect(await opacityAtFirstFrame(page, '.moment-stage .heading-3')).toBe(1)
  expect(await opacityAtFirstFrame(page, '.moment-level-track')).toBe(1)
  // The reveal's mark never shows without its words: the mark is inside them, one element that forms as one (its card is there first, quiet).
  const mark = await opacityAtFirstFrame(page, '.moment-reveal-words > :first-child')
  const words = await opacityAtFirstFrame(page, '.moment-reveal-words')
  expect(mark).toBeCloseTo(words, 5)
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

test('any key shows an answer’s moment at its final state at once: the feedback and the counter together', async ({ page }) => {
  const fake = await openRound(page, 2, HARD_ROUND_ITEMS)
  await answer(page, fake.answerOf(2))
  const moment = page.locator('.moment-answer')
  await expect(moment).toHaveAttribute('data-step', 'glint')
  await page.keyboard.press('Shift')
  await expect(moment).toHaveAttribute('data-motion', 'still')
  await expect(page.locator('.moment-bar')).toHaveAttribute('data-motion', 'still')
  // The counter shows the final XP at once.
  await expect(page.locator('.moment-counter-value')).toHaveText(`${String(fake.totalXp - fake.xpAtOpen)} XP`)
  // Nothing of the moment still plays (the rest of the page, such as the panel's own entrance, is not the moment's).
  const playing = await page.evaluate(() =>
    ['.moment-answer', '.moment-bar'].flatMap((selector) => document.querySelector(selector)?.getAnimations({ subtree: true }) ?? []).filter((animation) => animation.playState === 'running').map((animation) => (animation as CSSAnimation).animationName),
  )
  expect(playing).toEqual([])
})

test('a key still skips a moment that was held while the page settled or was off screen', async ({ page }) => {
  const fake = await openRound(page, 7)
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toHaveAttribute('data-motion', /running|paused/)
  // Long after the moment's own time: skipping is never taken away by the clock.
  await page.waitForTimeout(LADDER.refraction.motion.total + 500)
  await page.keyboard.press('Shift')
  await expect(stage).toHaveAttribute('data-motion', 'still')
})

test('a round under 6 of 8 is Steady: the same information, calm, a line about what comes next, and no light', async ({ page }) => {
  const fake = learner({ openAnswered: 0 })
  // Three missed, four right, then the last one answered here: 5 of 8.
  const roundId = fake.round?.id ?? ''
  for (let index = 0; index < 7; index++) {
    const item = fake.planned[index]
    if (!item) throw new Error('No item.')
    fake.answer(roundId, item.scenario.id, index < 3 ? (item.stored.answer === 'phishing' ? 'legitimate' : 'phishing') : item.stored.answer)
  }
  await mockApi(page, { learner: fake })
  await page.goto('/app/round')
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toHaveAttribute('data-step', /steady|glow/)
  await expect(stage).not.toHaveAttribute('data-light')
  await expect(stage.locator('.moment-light, .moment-sweep, .moment-edge')).toHaveCount(0)
  await expect(stage).toContainText('5 of 8')
  await expect(stage.getByText('The ones you missed are in Review, with their warning signs marked.')).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a summary drawn again after a reload shows its final state calmly, not as if newly earned', async ({ page }) => {
  const fake = await openRound(page, 7)
  await answer(page, fake.answerOf(7))
  await page.getByRole('button', { name: 'See your results' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Round complete' })).toBeFocused()
  await page.reload()
  const stage = page.getByRole('region', { name: 'Round complete' })
  await expect(stage).toBeVisible()
  await expect(stage).toHaveAttribute('data-motion', 'still')
  expect(await page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  await expect(stage).toContainText(`+${String(fake.summaries.values().next().value?.xp.total ?? 0)} XP`)
})

test('a frosted band keeps scrolled content out of view around the header and the round bar, and a focused control is never hidden under them', async ({ page }) => {
  const fake = await openRound(page, 2)
  await answer(page, fake.answerOf(2))
  await expect(page.getByRole('heading', { level: 2, name: 'Correct' })).toBeFocused()
  // Scrolled to the bottom: the bar is held under the header, with the feedback scrolling beneath both.
  await page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
  })
  const viewport = page.viewportSize()
  const band = await page.locator('.round-band').boundingBox()
  const bar = await page.locator('.moment-bar').boundingBox()
  const header = await page.locator('header nav').boundingBox()
  if (!viewport || !band || !bar || !header) throw new Error('No band, bar or header.')
  // From the top edge, across the whole width, to below the bar: nothing scrolls into view between or around them.
  expect(band.y).toBe(0)
  expect(band.width).toBe(viewport.width)
  expect(band.y + band.height).toBeGreaterThan(bar.y + bar.height)
  expect(band.y + band.height).toBeGreaterThan(header.y + header.height)
  // A control near the top that takes focus comes into view below the bar.
  const leave = page.getByRole('link', { name: 'Save and leave' })
  await leave.focus()
  await expect.poll(async () => (await leave.boundingBox())?.y ?? -1).toBeGreaterThanOrEqual(bar.y + bar.height)
  // The band goes with the round's bar.
  await page.getByRole('button', { name: 'Next message' }).click()
  await expect(page.locator('.round-band')).toHaveCount(1)
})

test('sound is offered once, after the first right answer, above Next message, without taking focus, and turned on in one press', async ({ page }) => {
  const fake = await openRound(page, 0)
  await answer(page, fake.answerOf(0))
  await expect(page.getByRole('heading', { level: 2, name: 'Correct' })).toBeFocused()
  const offer = page.getByRole('group', { name: /^Sound (and vibration )?can mark right answers and milestones\./ })
  await expect(offer).toBeAttached()
  // In the page, after the feedback and above Next message (met before moving on, at phone width too), never a dialog.
  const next = page.getByRole('button', { name: 'Next message' })
  // Measured once the answer's moment has settled (its parts rise into place).
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== 'running'))
  const card = await offer.boundingBox()
  const button = await next.boundingBox()
  if (!card || !button) throw new Error('No offer or Next.')
  expect(card.y + card.height).toBeLessThanOrEqual(button.y)
  // A keyboard meets it first: Tab from the offer's last button reaches Next.
  await offer.getByRole('button', { name: 'No thanks' }).focus()
  await page.keyboard.press('Tab')
  await expect(next).toBeFocused()
  await page.getByRole('heading', { level: 2, name: 'Correct' }).focus()
  await offer.scrollIntoViewIfNeeded()
  await expect(offer).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  // The round bar's speaker says the same setting, off.
  const speaker = page.locator('.moment-bar').getByRole('switch', { name: 'Sound' })
  await expect(speaker).toHaveAttribute('aria-checked', 'false')
  await offer.getByRole('button', { name: /^Turn (on sound|them on)$/ }).click()
  const line = page.getByText(/^Sound (and vibration are|is) on\./)
  await expect(line).toBeFocused()
  await expect(speaker).toHaveAttribute('aria-checked', 'true')
  // The footer's Sound and motion group holds every setting, the same one.
  const settings = page.getByRole('contentinfo').getByRole('group', { name: 'Sound and motion' })
  await expect(settings.getByRole('switch', { name: 'Sound' })).toHaveAttribute('aria-checked', 'true')
  await expect(settings.getByRole('button', { name: 'Pause animations' })).toBeVisible()
  await expectAccessible(page)
  // Never offered again: the next right answer, and after a reload.
  await page.getByRole('button', { name: 'Next message' }).click()
  await answer(page, fake.answerOf(1))
  await expect(page.getByRole('heading', { level: 2, name: 'Correct' })).toBeVisible()
  await expect(offer).toHaveCount(0)
  await page.reload()
  await expect(speaker).toHaveAttribute('aria-checked', 'true')
})

test('the speaker in the round bar turns sound on and off in one press, in view and without widening the page', async ({ page }) => {
  await page.addInitScript((key) => {
    window.localStorage.setItem(key, 'made')
  }, soundKeys(DANA.sub).offer)
  await openRound(page, 0)
  const speaker = page.locator('.moment-bar').getByRole('switch', { name: 'Sound' })
  await expect(speaker).toBeVisible()
  await expect(speaker).toHaveAttribute('aria-checked', 'false')
  // The bar keeps its height: the speaker sits inside it.
  const bar = await page.locator('.moment-bar').boundingBox()
  const button = await speaker.boundingBox()
  if (!bar || !button) throw new Error('No bar or speaker.')
  expect(button.y).toBeGreaterThanOrEqual(bar.y - 1)
  expect(button.y + button.height).toBeLessThanOrEqual(bar.y + bar.height + 1)
  // Its press area is at least 44 px square (the independent review of #32): a press 8 px beyond its drawn edge still lands on it.
  const centre = { x: button.x + button.width / 2, y: button.y + button.height / 2 }
  for (const [dx, dy] of [[-22 + 1, 0], [22 - 1, 0], [0, -22 + 1], [0, 22 - 1]] as const) {
    expect(await page.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.closest('[role="switch"]')?.getAttribute('aria-label') ?? null, { x: centre.x + dx, y: centre.y + dy }), `${String(dx)}, ${String(dy)}`).toBe('Sound')
  }
  await speaker.click()
  await expect(speaker).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByText('Sound on.', { exact: true })).toBeAttached()
  await speaker.click()
  await expect(speaker).toHaveAttribute('aria-checked', 'false')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  // The footer says where vibration works, on a device that cannot.
  await expect(page.getByRole('contentinfo').getByText(/Vibration works on Android phones|Vibration follows your phone/)).toBeVisible()
})
