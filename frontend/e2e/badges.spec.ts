// The badge art in a real browser (src/progression/badges, design rules B4), in all four looks:
// the achievement shelf on Progress (the earned ones as trophies, then what is still to earn, the art
// crisp and in its fixed box) and the detail dialog (the browser's modal: focus inside, Escape,
// focus back), each checked with axe and for overflow at phone width.
import { expect, test, type Locator, type Page } from '@playwright/test'
import { LADDER } from '../src/reward/ladder.ts'
import { expectAccessible, expectNoHorizontalOverflow, learner, mockApi, signIn } from './support.ts'

const EARNED = ['first_catch', 'no_overreach', 'domain_eye', 'comeback', 'reporter', 'steady'] as const

test.beforeEach(async ({ page }) => {
  await signIn(page)
  await mockApi(page, { learner: learner({ earned: [...EARNED] }) })
})

async function openShelf(page: Page): Promise<Locator> {
  await page.goto('/app/progress')
  const shelf = page.getByRole('region', { name: 'Achievements' })
  await expect(shelf.getByRole('heading', { level: 3, name: 'Earned' })).toBeVisible()
  return shelf
}

test('the shelf shows the earned ones as trophies, then what is still to earn, each named with its state', async ({ page }) => {
  const shelf = await openShelf(page)
  await expect(shelf.getByText('6 of 14 earned')).toBeVisible()
  await expect(shelf.locator('.achievement-segment')).toHaveCount(14)
  await expect(shelf.locator('.achievement-segment[data-lit]')).toHaveCount(6)
  // The trophies: by group, the day streak last, each a button that says its state, group and rule.
  const earned = shelf.getByRole('list', { name: 'Earned' })
  await expect(earned.getByRole('button')).toHaveText(['First catch', 'No overreach', 'Domain eye', 'Comeback', 'Reporter', 'Steady'])
  await expect(earned.getByRole('button', { name: 'Domain eye' })).toHaveAccessibleDescription(/^Earned\. Mastery\. /)
  // Still to earn: by group, the rule on screen, the state said once and to a screen reader with each.
  const rest = shelf.getByRole('region', { name: 'Still to earn' })
  await expect(rest.getByRole('heading', { level: 4 })).toHaveText(['Skill', 'Mastery', 'Discovery', 'Consistency'])
  await expect(rest.getByRole('list', { name: 'Mastery' }).getByRole('button')).toHaveText(['Cool under pressure', 'Credential guard', 'Sender check'])
  await expect(rest.getByRole('button', { name: 'Sender check' })).toHaveAccessibleDescription(/^Not earned yet\. Catch 9 in 10/)
  // Every hidden achievement is found here, so the shelf does not say more exist.
  await expect(shelf.getByText('Some achievements appear only once you earn them.')).toHaveCount(0)

  // The art: decoration only, in its fixed box: trophies at 64 with their glass, the rest calm outlines at 40.
  for (const [state, size, count] of [['earned', 64, 6], ['locked', 40, 8]] as const) {
    const art = shelf.locator(`.badge-art[data-state="${state}"]`)
    await expect(art).toHaveCount(count)
    for (const badge of await art.all()) {
      await expect(badge).toHaveAttribute('aria-hidden', 'true')
      const box = await badge.boundingBox()
      expect(box?.width).toBe(size)
      expect(box?.height).toBe(size)
    }
  }
  // Every gradient id on the page is unique.
  const duplicates = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('.badge-art [id]')].map((element) => element.id)
    return ids.filter((id, index) => ids.indexOf(id) !== index)
  })
  expect(duplicates).toEqual([])
  // The glass is painted: the earned body is a gradient the page shows through, not an unresolved paint.
  const body = shelf.locator('.badge-art[data-state="earned"] .ba-glass path').first()
  expect(await body.evaluate((element) => getComputedStyle(element).fill)).toMatch(/^url\("?#ba/)
  const tint = await shelf.locator('.badge-art[data-state="earned"] .ba-body-1').first().evaluate((element) => Number(getComputedStyle(element).stopOpacity))
  expect(tint).toBeGreaterThan(0)
  expect(tint).toBeLessThan(1)

  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a badge opens its detail: the art large, its rule and state read, the page held still, Escape and Close return to it', async ({ page }) => {
  const shelf = await openShelf(page)
  const trigger = shelf.getByRole('button', { name: 'Reporter' })
  await trigger.scrollIntoViewIfNeeded()
  const scrolled = await page.evaluate(() => window.scrollY)
  await trigger.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Reporter' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toHaveAccessibleDescription('Check 5 real messages with the analyzer. Earned')
  await expect(dialog.getByText('Discovery')).toBeVisible()
  const art = dialog.locator('.badge-art[data-size="128"][data-state="earned"]')
  await expect(art).toBeVisible()
  const box = await art.boundingBox()
  expect(box?.width).toBe(128)
  // At 128 the glass has its volume, its filters over its own box, its ids its own.
  await expect(art).toHaveAttribute('data-volume', '')
  expect(await art.locator('filter').count()).toBeGreaterThan(0)
  expect(await art.locator('.ba-v-light').count()).toBe(1)
  // Modal: focus is inside, the page behind is out of reach and does not scroll under the dialog.
  await expect(dialog.getByRole('button', { name: 'Close' })).toBeFocused()
  for (let press = 0; press < 3; press++) {
    await page.keyboard.press('Tab')
    expect(await page.evaluate(() => document.activeElement === document.body || document.activeElement?.closest('dialog') !== null)).toBe(true)
  }
  await page.mouse.move(10, 10)
  await page.mouse.wheel(0, 800)
  await page.waitForTimeout(200)
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled)
  await dialog.getByRole('button', { name: 'Close' }).focus()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(trigger).toBeFocused()
  // Closed, the page scrolls again.
  const closedAt = await page.evaluate(() => window.scrollY)
  expect(await page.evaluate(() => document.body.style.overflow)).toBe('')
  await page.mouse.wheel(0, closedAt > 400 ? -400 : 400)
  await expect.poll(() => page.evaluate(() => window.scrollY)).not.toBe(closedAt)

  // A locked one, by pointer on its art (the whole row is the target), closed with its button.
  const cleanArt = shelf.getByRole('listitem').filter({ has: page.getByRole('button', { name: 'Clean round' }) }).locator('.badge-art')
  await cleanArt.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  const row = await cleanArt.boundingBox()
  await page.mouse.click((row?.x ?? 0) + (row?.width ?? 0) / 2, (row?.y ?? 0) + (row?.height ?? 0) / 2)
  const locked = page.getByRole('dialog', { name: 'Clean round' })
  await expect(locked.getByText('Not earned yet')).toBeVisible()
  await expect(locked.locator('.badge-art[data-state="locked"]')).toBeVisible()
  await locked.getByRole('button', { name: 'Close' }).click()
  await expect(locked).toBeHidden()
  await expect(shelf.getByRole('button', { name: 'Clean round' })).toBeFocused()
})

test('draws the large badge without its volume under forced colours: plain glass, no filters, and still all there', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' })
  const shelf = await openShelf(page)
  await shelf.getByRole('button', { name: 'Reporter' }).click()
  const art = page.getByRole('dialog', { name: 'Reporter' }).locator('.badge-art[data-size="128"][data-state="earned"]')
  await expect(art).toBeVisible()
  await expect(art).not.toHaveAttribute('data-volume')
  expect(await art.locator('filter, [filter], .ba-volume').count()).toBe(0)
  expect(await art.locator('.ba-glass, .ba-glyph').count()).toBe(2)
  await expectAccessible(page)
})

test('prints the large badge as plain glass: on paper there is no light behind it, so the volume’s filters go (Codex’s review of #38)', async ({ page }) => {
  const shelf = await openShelf(page)
  await shelf.getByRole('button', { name: 'Reporter' }).click()
  const art = page.getByRole('dialog', { name: 'Reporter' }).locator('.badge-art[data-size="128"][data-state="earned"]')
  await expect(art).toHaveAttribute('data-volume', '')
  // Printing: followed live, as the print preview opens on the page as it is.
  await page.emulateMedia({ media: 'print' })
  await expect(art).not.toHaveAttribute('data-volume')
  expect(await art.locator('filter, [filter], .ba-volume').count()).toBe(0)
  expect(await art.locator('.ba-glass, .ba-glyph').count()).toBe(2)
  await page.emulateMedia({ media: 'screen' })
  await expect(art).toHaveAttribute('data-volume', '')
})

/** When the last animation declared on `selector` (and inside it) ends: its delay plus its duration, in ms, from the computed styles. */
function declaredEnd(page: Page, selector: string) {
  return page.evaluate((target) => {
    const ms = (value: string) => (value.endsWith('ms') ? Number.parseFloat(value) : Number.parseFloat(value) * 1000)
    const found: string[] = []
    let end = 0
    for (const scope of document.querySelectorAll(target)) {
      for (const element of [scope, ...scope.querySelectorAll('*')]) {
        const style = getComputedStyle(element)
        const names = style.animationName.split(',').map((name) => name.trim())
        const durations = style.animationDuration.split(',').map((value) => ms(value.trim()))
        const delays = style.animationDelay.split(',').map((value) => ms(value.trim()))
        names.forEach((name, index) => {
          if (name === 'none') return
          found.push(name)
          end = Math.max(end, (delays[index % delays.length] ?? 0) + (durations[index % durations.length] ?? 0))
        })
      }
    }
    return { found, end }
  }, selector)
}

test('an achievement earned in a round forms its badge in the summary, within the step’s time, and rests composed', async ({ page }) => {
  // A learner one answer from the end of a round who has not caught a phishing message before: the round earns First catch.
  const fake = learner({ openAnswered: 7, earned: [] })
  await mockApi(page, { learner: fake })
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-rounds-note', 'seen')
  })
  await page.goto('/app/round')
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(7) === 'phishing' ? 'Phishing' : 'Legitimate' }).click()
  await page.getByRole('button', { name: 'See your results' }).click()
  const stage = page.getByRole('region', { name: 'Round complete' })
  const card = stage.getByRole('note', { name: 'Achievement earned' })
  await expect(card).toContainText('Achievement earned: First catch.')
  const step = (await stage.getAttribute('data-step')) as keyof typeof LADDER
  // The earned moment draws the badge large, with its volume (BadgeArt's VolumeInside): filters, inside its own box.
  const badge = card.locator('.moment-reveal-badge .badge-art[data-size="128"][data-state="earned"][data-group="skill"][data-volume]')
  await expect(badge).toBeAttached()
  expect(await badge.locator('filter').count()).toBeGreaterThan(0)
  // Its glass assembles within the summary's own step: it settles as the body and its volume's walls gather round its glyph, the
  // light travels through the volume, the caustic, the highlight, the fringe and the hot spot light, the cut's shadow gathers with
  // the glass, and the band of light crosses it.
  const { found, end } = await declaredEnd(page, '.moment-reveal-badge')
  expect(found).toEqual(['moment-badge-settle', 'moment-badge-glass', 'moment-badge-glass', 'moment-badge-volume', 'moment-badge-caustic', 'moment-badge-light', 'moment-badge-light', 'moment-badge-light', 'moment-badge-glass', 'moment-badge-sheen'])
  expect(end).toBeLessThanOrEqual(LADDER[step].motion.total)
  // Its glyph never waits for the glass: at every moment it is exactly as visible as the words it arrives with (nothing
  // between them fades it, and its own opacity never moves), so once the words are whole the glyph is whole while the
  // glass is still forming. Sampled with every animation held at the same time: the start of the words' forming, its
  // middle and its end (Codex's verification of #33: the glyph's own opacity alone said nothing of its ancestors).
  const frames = await page.evaluate(() => {
    const one = (selector: string) => {
      const element = document.querySelector(selector)
      if (!element) throw new Error(`No ${selector}.`)
      return element
    }
    const words = one('.moment-reveal-words')
    const glyph = one('.moment-reveal-badge .ba-glyph')
    const fringe = one('.moment-reveal-badge .ba-fringe')
    const effective = (element: Element) => {
      let opacity = 1
      for (let node: Element | null = element; node; node = node.parentElement) opacity *= Number(getComputedStyle(node).opacity)
      return opacity
    }
    const between = (element: Element) => {
      let opacity = 1
      for (let node = element.parentElement; node && node !== words; node = node.parentElement) opacity *= Number(getComputedStyle(node).opacity)
      return opacity
    }
    const animations = document.getAnimations()
    const form = animations.find((animation) => (animation as CSSAnimation).animationName === 'moment-form')
    const timing = form?.effect?.getComputedTiming()
    if (!timing) throw new Error('The words do not form.')
    const start = timing.delay ?? 0
    const finish = Number(timing.endTime ?? 0)
    const sampled = [start, (start + finish) / 2, finish].map((time) => {
      for (const animation of animations) {
        animation.pause()
        animation.currentTime = time
      }
      return { words: effective(words), between: between(glyph), own: getComputedStyle(glyph).opacity, fringe: effective(fringe) }
    })
    for (const animation of animations) animation.finish()
    return sampled
  })
  for (const frame of frames) expect(frame.between).toBe(1)
  expect(new Set(frames.map((frame) => frame.own)).size).toBe(1)
  expect(frames[0]?.words).toBeLessThan(1)
  expect(frames.at(-1)?.words).toBe(1)
  expect(frames.at(-1)?.fringe).toBeLessThan(1)
  // And then rests whole: full size and opacity, the sheen gone.
  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  const [opacity, transform] = await card.locator('.moment-reveal-badge').evaluate((element) => [getComputedStyle(element).opacity, getComputedStyle(element).transform])
  expect(opacity).toBe('1')
  // The animation fills forward at its own end, the identity.
  expect(['none', 'matrix(1, 0, 0, 1, 0, 0)']).toContain(transform)
  expect(await card.locator('.ba-sheen').evaluate((element) => getComputedStyle(element).opacity)).toBe('0')
  for (const part of ['.ba-glass', '.ba-highlight', '.ba-caustic', '.ba-fringe', '.ba-v-inside', '.ba-v-cut', '.ba-v-light', '.ba-v-glints']) {
    expect(await card.locator(part).evaluate((element) => getComputedStyle(element).opacity), part).toBe('1')
  }
  await expectAccessible(page)
})

test('reduced motion shows the summary’s badge formed at once', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const fake = learner({ openAnswered: 7, earned: [] })
  await mockApi(page, { learner: fake })
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-rounds-note', 'seen')
  })
  await page.goto('/app/round')
  await page.getByRole('group', { name: 'Your answer' }).getByRole('button', { name: fake.answerOf(7) === 'phishing' ? 'Phishing' : 'Legitimate' }).click()
  await page.getByRole('button', { name: 'See your results' }).click()
  const reveal = page.locator('.moment-reveal-badge')
  await expect(reveal.locator('.badge-art')).toBeVisible()
  expect(await page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  expect(await reveal.evaluate((element) => getComputedStyle(element).opacity)).toBe('1')
})

test('the shelf says hidden achievements exist without naming them, and Home features no streak', async ({ page }) => {
  await mockApi(page, { learner: learner({ earned: ['first_catch', 'steady', 'week'] }) })
  const shelf = await openShelf(page)
  await expect(shelf.getByText('Some achievements appear only once you earn them.')).toBeVisible()
  // The day streaks are trophies too, after everything that shows a skill.
  await expect(shelf.getByRole('list', { name: 'Earned' }).getByRole('button')).toHaveText(['First catch', 'Steady', 'Week'])
  await expect(shelf.getByRole('button', { name: 'Comeback' })).toHaveCount(0)
  await page.goto('/app')
  const card = page.getByRole('region', { name: 'Achievements' })
  await expect(card.getByText('3 of 13 earned')).toBeVisible()
  await expect(card.getByRole('listitem')).toHaveCount(1)
  await expect(card.getByText('First catch')).toBeVisible()
  await expect(card.getByText(/Steady|Week/)).toHaveCount(0)
  await expectAccessible(page)
})
