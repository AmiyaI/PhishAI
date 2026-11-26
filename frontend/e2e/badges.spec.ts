// The badge art in a real browser (src/progression/badges, design rules B4), in all four looks:
// the achievement shelf on Progress (grouped lists, each badge named with its state, the art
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
  await expect(shelf.getByRole('heading', { level: 3, name: 'Skill' })).toBeVisible()
  return shelf
}

test('the shelf groups the achievements, earned first, each named with its state', async ({ page }) => {
  const shelf = await openShelf(page)
  await expect(shelf.getByText('6 of 14 earned')).toBeVisible()
  await expect(shelf.getByRole('heading', { level: 3 })).toHaveText(['Skill', 'Mastery', 'Discovery', 'Consistency'])
  const mastery = shelf.getByRole('list', { name: 'Mastery' })
  await expect(mastery.getByRole('listitem')).toHaveCount(5)
  await expect(mastery.getByRole('button')).toHaveText(['Domain eye', 'Comeback', 'Cool under pressure', 'Credential guard', 'Sender check'])
  // Every badge says its state in words, beside the art and to a screen reader.
  await expect(mastery.getByRole('button', { name: 'Domain eye' })).toHaveAccessibleDescription('Earned')
  await expect(mastery.getByRole('button', { name: 'Sender check' })).toHaveAccessibleDescription('Not earned yet')
  // Every hidden achievement is found here, so the shelf does not say more exist.
  await expect(shelf.getByText('Some achievements appear only once you earn them.')).toHaveCount(0)

  // The art: one per achievement, decoration only, in its fixed box, earned glass and locked outlines.
  const art = shelf.locator('.badge-art')
  await expect(art).toHaveCount(14)
  for (const badge of await art.all()) {
    await expect(badge).toHaveAttribute('aria-hidden', 'true')
    const box = await badge.boundingBox()
    expect(box?.width).toBe(40)
    expect(box?.height).toBe(40)
  }
  await expect(shelf.locator('.badge-art[data-state="earned"]')).toHaveCount(6)
  await expect(shelf.locator('.badge-art[data-state="locked"]')).toHaveCount(8)
  // Every gradient id on the page is unique.
  const duplicates = await page.evaluate(() => {
    const ids = [...document.querySelectorAll('.badge-art [id]')].map((element) => element.id)
    return ids.filter((id, index) => ids.indexOf(id) !== index)
  })
  expect(duplicates).toEqual([])
  // The glass is painted: the earned face is the violet core, not an unresolved paint.
  const face = shelf.locator('.badge-art[data-state="earned"] svg path').nth(1)
  expect(await face.evaluate((element) => getComputedStyle(element).fill)).toMatch(/^url\("?#ba/)

  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})

test('a badge opens its detail: the art large, its rule and state, Escape and Close return to it', async ({ page }) => {
  const shelf = await openShelf(page)
  const trigger = shelf.getByRole('button', { name: 'Reporter' })
  await trigger.focus()
  await page.keyboard.press('Enter')
  const dialog = page.getByRole('dialog', { name: 'Reporter' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByText('Discovery')).toBeVisible()
  await expect(dialog.getByText('Check 5 real messages with the analyzer.')).toBeVisible()
  await expect(dialog.getByText('Earned', { exact: true })).toBeVisible()
  const art = dialog.locator('.badge-art[data-size="128"][data-state="earned"]')
  await expect(art).toBeVisible()
  const box = await art.boundingBox()
  expect(box?.width).toBe(128)
  // Modal: focus is inside, the page behind is out of reach.
  await expect(dialog.getByRole('button', { name: 'Close' })).toBeFocused()
  // Tab never reaches the page behind (it is inert): focus stays in the dialog or leaves for the browser's own controls.
  for (let press = 0; press < 3; press++) {
    await page.keyboard.press('Tab')
    expect(await page.evaluate(() => document.activeElement === document.body || document.activeElement?.closest('dialog') !== null)).toBe(true)
  }
  await dialog.getByRole('button', { name: 'Close' }).focus()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(trigger).toBeFocused()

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
  const badge = card.locator('.moment-reveal-badge .badge-art[data-size="64"][data-state="earned"][data-group="skill"]')
  await expect(badge).toBeAttached()
  // It forms (and its glass catches the band of light) within the summary's own step.
  const { found, end } = await declaredEnd(page, '.moment-reveal-badge')
  expect(found).toEqual(['moment-badge-form', 'moment-badge-sheen'])
  expect(end).toBeLessThanOrEqual(LADDER[step].motion.total)
  // And then rests whole: full size and opacity, the sheen gone.
  await expect.poll(() => page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').length)).toBe(0)
  const [opacity, transform] = await card.locator('.moment-reveal-badge').evaluate((element) => [getComputedStyle(element).opacity, getComputedStyle(element).transform])
  expect(opacity).toBe('1')
  // The animation fills forward at its own end, the identity.
  expect(['none', 'matrix(1, 0, 0, 1, 0, 0)']).toContain(transform)
  expect(await card.locator('.ba-sheen').evaluate((element) => getComputedStyle(element).opacity)).toBe('0')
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
  await expect(shelf.getByRole('button', { name: 'Comeback' })).toHaveCount(0)
  await page.goto('/app')
  const card = page.getByRole('region', { name: 'Achievements' })
  await expect(card.getByText('3 of 13 earned')).toBeVisible()
  await expect(card.getByRole('listitem')).toHaveCount(1)
  await expect(card.getByText('First catch')).toBeVisible()
  await expect(card.getByText(/Steady|Week/)).toHaveCount(0)
  await expectAccessible(page)
})
