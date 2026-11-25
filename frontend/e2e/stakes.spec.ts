// Why this matters, one fact at a time (StakesFacts.tsx): pinned on wide
// screens while the reader scrolls through five facts, a row of cards to
// swipe on a phone, and every fact at once when the animations are paused or
// reduced. The Firefox project without scroll timelines checks its static
// fallback in scroll-fallback.spec.ts.
import { expect, test, type Page } from '@playwright/test'
import { expectNoHorizontalOverflow, mockApi } from './support.ts'

const section = (page: Page) => page.locator('#why-it-matters')
const beats = (page: Page) => section(page).locator('.stakes-beat')
const dots = (page: Page) => section(page).getByRole('group', { name: 'Facts' }).getByRole('button')

/** The index of the fact on stage, from the dot marked current. */
async function current(page: Page): Promise<number> {
  return dots(page).evaluateAll((buttons) => buttons.findIndex((button) => button.getAttribute('aria-current') === 'true'))
}

/** Scrolls to a share (0 to 1) of the pinned distance, or before (negative) or past (over 1) it. */
async function scrollPinned(page: Page, share: number): Promise<void> {
  // The section arrives with the page's second chunk.
  await section(page).locator('.stakes-track').waitFor()
  await page.evaluate((value) => {
    const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
    const track = pick('#why-it-matters .stakes-track')
    const stage = pick('#why-it-matters .stakes-pin')
    const top = track.getBoundingClientRect().top + window.scrollY
    window.scrollTo({ top: top + value * (track.offsetHeight - stage.offsetHeight), behavior: 'instant' })
  }, share)
}

/** Where the stage sits: its top and bottom against the viewport and the track. */
function stageBox(page: Page) {
  return page.evaluate(() => {
    const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
    const track = pick('#why-it-matters .stakes-track').getBoundingClientRect()
    const stage = pick('#why-it-matters .stakes-pin').getBoundingClientRect()
    return { stageTop: stage.top, stageBottom: stage.bottom, trackTop: track.top, trackBottom: track.bottom }
  })
}

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test.describe('wide screens', () => {
  test.skip(({ isMobile }) => isMobile, 'the pinned stage is for tablets and up')

  test('holds the stage while the facts advance with the scroll, one at a time, and lets go at both ends', async ({ page }) => {
    await page.goto('/')
    await section(page).scrollIntoViewIfNeeded()
    await expect(section(page)).toHaveAttribute('data-layout', 'pinned')
    await expect(beats(page)).toHaveCount(5)

    // Before the track, the stage scrolls with the page.
    await scrollPinned(page, -0.3)
    let box = await stageBox(page)
    expect(Math.abs(box.stageTop - box.trackTop)).toBeLessThanOrEqual(1)
    expect(box.stageTop).toBeGreaterThan(0)

    // Through the track it holds at the top of the screen while each fact takes its turn.
    for (const [index, share] of [0.1, 0.3, 0.5, 0.7, 0.9].entries()) {
      await scrollPinned(page, share)
      await expect.poll(() => current(page)).toBe(index)
      box = await stageBox(page)
      expect(Math.abs(box.stageTop)).toBeLessThanOrEqual(1)
      await expect(beats(page).nth(index)).toHaveAttribute('data-state', 'active')
      await expect(beats(page).nth(index)).toHaveCSS('opacity', '1')
      for (const other of [0, 1, 2, 3, 4].filter((value) => value !== index)) {
        await expect(beats(page).nth(other)).toHaveAttribute('data-state', other < index ? 'before' : 'after')
      }
    }

    // Past it, the stage leaves with the bottom of the track: the page scrolls on, nothing is held.
    await scrollPinned(page, 1.4)
    box = await stageBox(page)
    expect(Math.abs(box.stageBottom - box.trackBottom)).toBeLessThanOrEqual(1)
    expect(box.stageTop).toBeLessThan(0)

    // The whole pinned distance is modest: under three screens of scroll for five facts.
    const distance = await page.evaluate(() => {
      const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
      const track = pick('#why-it-matters .stakes-track')
      return (track.offsetHeight - window.innerHeight) / window.innerHeight
    })
    expect(distance).toBeLessThanOrEqual(2.5)
  })

  test('a dot jumps to its fact, by pointer and by keyboard, and tabbing to a source brings its fact on stage', async ({ page }) => {
    await page.goto('/')
    await scrollPinned(page, 0.1)
    await expect.poll(() => current(page)).toBe(0)

    await dots(page).nth(3).click()
    await expect.poll(() => current(page)).toBe(3)
    await expect(dots(page).nth(3)).toHaveAccessibleName(/^Fact 4 of 5: /)

    await dots(page).nth(1).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => current(page)).toBe(1)

    // The source of the last fact, reached with the keyboard, is on stage when it has focus.
    const source = beats(page).nth(4).getByRole('link')
    await source.focus()
    await expect.poll(() => current(page)).toBe(4)
    await expect(source).toBeInViewport()
    await expect(beats(page).nth(4)).toHaveCSS('opacity', '1')
  })

  test('counts a number up as its fact arrives, and ends exactly on the figure', async ({ page }) => {
    await page.goto('/')
    await scrollPinned(page, 0.3)
    const figure = beats(page).nth(1).locator('.stakes-figure > [aria-hidden]')
    await expect(figure).toHaveText('$20.9 billion')
    // The screen reader text is the figure from the start.
    await expect(beats(page).nth(1).locator('.stakes-figure > .sr-only')).toHaveText('$20.9 billion')
  })

  for (const [width, height] of [
    [768, 1024],
    [1366, 657],
    [1440, 900],
    [1920, 1080],
  ] as const) {
    test(`every fact fits its stage with nothing cut off at ${String(width)}x${String(height)}`, async ({ page }) => {
      await page.setViewportSize({ width, height })
      await page.goto('/')
      await section(page).scrollIntoViewIfNeeded()
      for (const index of [0, 1, 2, 3, 4]) {
        await scrollPinned(page, (index + 0.5) / 5)
        await expect.poll(() => current(page)).toBe(index)
        const fits = await page.evaluate((position) => {
          const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
          const stage = pick('#why-it-matters .stakes-pin').getBoundingClientRect()
          const beat = document.querySelectorAll('#why-it-matters .stakes-beat')[position] as HTMLElement
          const box = beat.getBoundingClientRect()
          const figure = pick('.stakes-figure', beat)
          return {
            inside: box.top >= stage.top && box.bottom <= stage.bottom + 1 && box.right <= window.innerWidth,
            figureFits: figure.scrollWidth <= figure.clientWidth + 1,
            heading: pick('#stakes-heading').getBoundingClientRect().top >= 0,
          }
        }, index)
        expect(fits).toEqual({ inside: true, figureFits: true, heading: true })
      }
      await expectNoHorizontalOverflow(page)
    })
  }
})

test.describe('phones', () => {
  test.skip(({ isMobile }) => !isMobile, 'the swipe set is for phones')

  test('shows the facts as a row of cards to swipe, with dots that follow and jump', async ({ page }) => {
    await page.goto('/')
    await section(page).scrollIntoViewIfNeeded()
    await expect(section(page)).toHaveAttribute('data-layout', 'swipe')
    await expect(section(page).getByText('Swipe for all five')).toBeVisible()
    const row = section(page).locator('.stakes-beats')
    await row.scrollIntoViewIfNeeded()
    await expect.poll(() => current(page)).toBe(0)
    // The next card peeks in from the edge: a visible sign that the row goes on.
    const peek = await beats(page).nth(1).evaluate((node) => node.getBoundingClientRect().left)
    expect(peek).toBeLessThan(390)

    await row.evaluate((node) => {
      const cards = node.children
      node.scrollTo({ left: (cards[2] as HTMLElement).offsetLeft - (cards[0] as HTMLElement).offsetLeft, behavior: 'instant' })
    })
    await expect.poll(() => current(page)).toBe(2)

    await dots(page).nth(4).click()
    await expect.poll(() => current(page)).toBe(4)
    await expect(beats(page).nth(4)).toBeInViewport({ ratio: 0.9 })
    await expectNoHorizontalOverflow(page)
  })
})

for (const how of ['reduced motion', 'the pause control'] as const) {
  test(`with ${how}, every fact sits in a compact grid: all readable, nothing counting, nothing pinned`, async ({ page }) => {
    if (how === 'reduced motion') await page.emulateMedia({ reducedMotion: 'reduce' })
    else
      await page.addInitScript(() => {
        window.localStorage.setItem('phishai-motion', 'paused')
      })
    await page.goto('/')
    await section(page).scrollIntoViewIfNeeded()
    await expect(section(page)).toHaveAttribute('data-layout', 'static')
    await expect(section(page).getByRole('group', { name: 'Facts' })).toHaveCount(0)
    for (const index of [0, 1, 2, 3, 4]) {
      const beat = beats(page).nth(index)
      await beat.scrollIntoViewIfNeeded()
      await expect(beat).toBeVisible()
      await expect(beat).toHaveCSS('opacity', '1')
      await expect(beat).not.toHaveAttribute('data-state')
      const figure = beat.locator('.stakes-figure')
      expect(await figure.locator('[aria-hidden]').textContent()).toBe(await figure.locator('.sr-only').textContent())
    }
    // The AI strip's figures are all there at once.
    for (const figure of await section(page).locator('.stakes-ai-figure').all()) await expect(figure).toHaveAttribute('data-arrived', 'true')
    await expectNoHorizontalOverflow(page)
  })
}

test('the AI strip brings its three figures in one after another, and the voice line lights a part for each', async ({ page }) => {
  await page.goto('/')
  const strip = section(page).locator('.stakes-ai')
  await strip.scrollIntoViewIfNeeded()
  const figures = strip.locator('.stakes-ai-figure')
  await expect(figures.nth(2)).toHaveAttribute('data-arrived', 'true', { timeout: 5000 })
  await expect(strip.locator('.stakes-bar-slot[data-lit="false"]')).toHaveCount(0)
  await expect(figures.nth(2).locator('.stakes-figure > [aria-hidden]')).toHaveText('22,364')
})
