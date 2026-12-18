// Why this matters, one fact at a time (StakesFacts.tsx): pinned on wide
// screens while the reader scrolls through five facts, a row of cards to
// swipe on a phone, and every fact at once when the animations are paused or
// reduced. The Firefox project without scroll timelines checks its static
// fallback in scroll-fallback.spec.ts.
import { expect, test, type Page } from '@playwright/test'
import { expectNoHorizontalOverflow, mockApi, revealAll } from './support.ts'

const section = (page: Page) => page.locator('#why-it-matters')
const beats = (page: Page) => section(page).locator('.stakes-beat')
const dots = (page: Page) => section(page).getByRole('group', { name: 'Facts' }).getByRole('button')

/** The index of the fact on stage, from the dot marked current. */
async function current(page: Page): Promise<number> {
  return dots(page).evaluateAll((buttons) => buttons.findIndex((button) => button.getAttribute('aria-current') === 'true'))
}

/** Scrolls to a share (0 to 1) of the pinned distance, or before (negative) or past (over 1) it. The stage holds at its sticky top. */
async function scrollPinned(page: Page, share: number): Promise<void> {
  // The section arrives with the page's second chunk.
  await section(page).locator('.stakes-track').waitFor()
  await page.evaluate((value) => {
    const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
    const track = pick('#why-it-matters .stakes-track')
    const stage = pick('#why-it-matters .stakes-pin')
    const top = track.getBoundingClientRect().top + window.scrollY
    const held = Number.parseFloat(getComputedStyle(stage).top)
    window.scrollTo({ top: top - held + value * (track.offsetHeight - stage.offsetHeight), behavior: 'instant' })
  }, share)
}

/** Where the stage sits: its top and bottom against the viewport and the track, where it holds, and the header's bottom edge. */
function stageBox(page: Page) {
  return page.evaluate(() => {
    const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
    const track = pick('#why-it-matters .stakes-track').getBoundingClientRect()
    const stageElement = pick('#why-it-matters .stakes-pin')
    const stage = stageElement.getBoundingClientRect()
    return {
      stageTop: stage.top,
      stageBottom: stage.bottom,
      trackTop: track.top,
      trackBottom: track.bottom,
      held: Number.parseFloat(getComputedStyle(stageElement).top),
      header: pick('header').getBoundingClientRect().bottom,
    }
  })
}

type Frame = { texts: (string | null)[]; lowest: number; glyphLowest: number; rising: boolean; intrusion: number; clipped: number }
/** The page's window, holding the sampling in progress. */
type Sampled = { stakesSampling?: Promise<Frame[]> }

/**
 * Samples, on every frame for `ms` while `act` runs and after, the text every
 * figure in `selector` shows, how faded the figure and its faintest character are,
 * and whether any character is still rising. `intrusion` is how far the visible
 * part of any character reaches into its label (the lower of the character's
 * box and the figure's clip, against the label's top; above zero is an
 * overlap), and `clipped` how far any character's box reaches past the clip.
 * The last frame is taken once every animation of the figures has finished, so
 * it is the settled figure however slow the machine.
 */
async function sampleFigures(page: Page, selector: string, ms: number, act: () => Promise<unknown>): Promise<Frame[]> {
  await page.evaluate(
    ([figures, duration]) => {
      ;(window as Sampled).stakesSampling = (async () => {
        const frames: Frame[] = []
        const end = performance.now() + duration
        const measure = (): Frame => {
          const shown = [...document.querySelectorAll(figures)]
          return {
            texts: shown.map((node) => node.textContent),
            // The figure fades in whole; its characters only rise. Lowest opacity of the figure, and of any one character.
            lowest: Math.min(1, ...shown.map((node) => Number(getComputedStyle(node).opacity))),
            glyphLowest: Math.min(1, ...shown.flatMap((node) => [...node.querySelectorAll('.stakes-glyph')].map((glyph) => Number(getComputedStyle(glyph).opacity)))),
            rising: shown.some((node) => [...node.querySelectorAll('.stakes-glyph')].some((glyph) => getComputedStyle(glyph).transform !== 'none' && getComputedStyle(glyph).transform !== 'matrix(1, 0, 0, 1, 0, 0)')),
            ...shown.reduce(
              (worst, node) => {
                const label = node.closest('li')?.querySelector(':scope > p:not(.stakes-figure)')
                if (!label) throw new Error('A figure without its label.')
                // The clip's bottom edge, from the computed inset() in pixels (one to four values, as in a margin: the bottom is the third, else the first); none clips nothing.
                const clip = getComputedStyle(node).clipPath
                const insets = /^inset\(([^)]*)\)$/.exec(clip)?.[1]?.split(' ').map((value) => Number.parseFloat(value))
                if (clip !== 'none' && (!insets || insets.length > 4 || insets.some(Number.isNaN))) throw new Error(`Cannot read the clip ${clip}.`)
                const clipBottom = insets ? node.getBoundingClientRect().bottom - (insets[2] ?? insets[0] ?? 0) : Infinity
                const glyphBottom = Math.max(...[...node.querySelectorAll('.stakes-glyph')].map((glyph) => glyph.getBoundingClientRect().bottom))
                return {
                  intrusion: Math.max(worst.intrusion, Math.min(glyphBottom, clipBottom) - label.getBoundingClientRect().top),
                  clipped: Math.max(worst.clipped, glyphBottom - clipBottom),
                }
              },
              { intrusion: -Infinity, clipped: -Infinity },
            ),
          }
        }
        while (performance.now() < end) {
          frames.push(measure())
          await new Promise((resolve) => requestAnimationFrame(resolve))
        }
        const running = [...document.querySelectorAll(figures)].flatMap((node) => node.getAnimations({ subtree: true }))
        await Promise.all(running.map((animation) => animation.finished.catch(() => undefined)))
        frames.push(measure())
        return frames
      })()
    },
    [selector, ms] as const,
  )
  await act()
  return page.evaluate(() => (window as Sampled).stakesSampling ?? Promise.resolve([]))
}

type FocusSeen = { focused: boolean; state: string | null; firstFrame: number; othersFirstFrame: number }

/**
 * Presses Tab from the focusable element `from` (focused without scrolling) and records how
 * visible `target` is on the first frame painted after focus lands on it (nothing is painted
 * before): the product of its own and its ancestors' opacity, what a reader sees of the link and
 * its ring. `state` is the `container`'s `stateAttribute` as focus lands, before any of the page's
 * own handlers run, and `othersFirstFrame` the most visible of the container's siblings on that
 * frame.
 */
async function tabInto(page: Page, from: string, target: string, container: string, stateAttribute: string): Promise<FocusSeen> {
  await page.evaluate(
    ([fromSelector, targetSelector, containerSelector, attribute]) => {
      const visible = (node: Element | null): number => {
        let opacity = 1
        for (let at = node; at; at = at.parentElement) opacity *= Number(getComputedStyle(at).opacity)
        return opacity
      }
      const link = document.querySelector(targetSelector)
      const box = link?.closest(containerSelector)
      if (!link || !box) throw new Error('No target.')
      document.querySelector<HTMLElement>(fromSelector)?.focus({ preventScroll: true })
      ;(window as { focusSeen?: Promise<FocusSeen> }).focusSeen = new Promise((resolve) => {
        // On the window in the capture phase, so it runs before the page's own focus handlers.
        window.addEventListener(
          'focusin',
          () => {
            const state = box.getAttribute(attribute)
            requestAnimationFrame(() => {
              const others = [...(box.parentElement?.children ?? [])].filter((other) => other !== box)
              resolve({ focused: document.activeElement === link, state, firstFrame: visible(link), othersFirstFrame: Math.max(0, ...others.map(visible)) })
            })
          },
          { once: true, capture: true },
        )
      })
    },
    [from, target, container, stateAttribute] as const,
  )
  await page.keyboard.press('Tab')
  return page.evaluate(() => (window as { focusSeen?: Promise<FocusSeen> }).focusSeen ?? Promise.reject(new Error('No focus seen.')))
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
    expect(box.stageTop).toBeGreaterThan(box.held)

    // Through the track it holds, clear of the header, while each fact takes its turn.
    for (const [index, share] of [0.1, 0.3, 0.5, 0.7, 0.9].entries()) {
      await scrollPinned(page, share)
      await expect.poll(() => current(page)).toBe(index)
      box = await stageBox(page)
      expect(Math.abs(box.stageTop - box.held)).toBeLessThanOrEqual(1)
      expect(box.stageTop).toBeGreaterThan(box.header)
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

    // Each fact has a little over half a screen of scroll: long enough to read, under three screens for all five.
    const distance = await page.evaluate(() => {
      const pick = (selector: string, root: ParentNode = document) => { const node = root.querySelector<HTMLElement>(selector); if (!node) throw new Error(selector); return node }
      const track = pick('#why-it-matters .stakes-track')
      const stage = pick('#why-it-matters .stakes-pin')
      return (track.offsetHeight - stage.offsetHeight) / window.innerHeight / 5
    })
    expect(distance).toBeGreaterThanOrEqual(0.55)
    expect(distance).toBeLessThanOrEqual(0.6)
  })

  for (const [width, height] of [
    [1440, 900],
    [1366, 657],
    [768, 1024],
  ] as const) {
    test(`holds the stage centred and lets the next content follow at once when it lets go, at ${String(width)}x${String(height)}`, async ({ page }) => {
      await page.setViewportSize({ width, height })
      await page.goto('/')
      await scrollPinned(page, 0.5)
      const box = await stageBox(page)
      // Centred on the screen, or as close as the header allows.
      expect(Math.abs(box.stageTop - Math.max(box.held, (height - (box.stageBottom - box.stageTop)) / 2))).toBeLessThanOrEqual(1)
      expect(box.stageTop).toBeGreaterThan(box.header)
      // Just past the track, the AI strip follows the last fact at the page's usual section spacing, not a screen of empty ground.
      await scrollPinned(page, 1.05)
      const gap = await page.evaluate(() => {
        const stage = document.querySelector('#why-it-matters .stakes-pin')?.getBoundingClientRect()
        const strip = document.querySelector('#why-it-matters .stakes-ai')?.getBoundingClientRect()
        return stage && strip ? strip.top - stage.bottom : Infinity
      })
      expect(gap).toBeGreaterThan(0)
      expect(gap).toBeLessThanOrEqual(80)
    })
  }

  test('pins only a stage that fits under the header, and lays the facts out static on a short window', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 512 })
    await page.goto('/')
    await section(page).scrollIntoViewIfNeeded()
    await expect(section(page)).toHaveAttribute('data-layout', 'static')
    for (const index of [0, 1, 2, 3, 4]) await expect(beats(page).nth(index)).toHaveCSS('opacity', '1')
    // Taller again at the same width, it pins.
    await page.setViewportSize({ width: 768, height: 1024 })
    await expect(section(page)).toHaveAttribute('data-layout', 'pinned')
  })

  test('shows every sourced figure at its true value on every frame while it arrives, facts and AI strip alike', async ({ page }) => {
    await page.goto('/')
    await scrollPinned(page, 0.3)
    await expect.poll(() => current(page)).toBe(1)
    // Each fact taking the stage, the first one included (back from the second).
    for (const index of [0, 1, 2, 3, 4]) {
      const share = (index + 0.5) / 5
      const figure = `#why-it-matters .stakes-beat:nth-child(${String(index + 1)}) .stakes-figure > [aria-hidden]`
      const frames = await sampleFigures(page, figure, 1400, () => scrollPinned(page, share))
      const truth = await beats(page).nth(index).locator('.stakes-figure > .sr-only').textContent()
      expect(frames.length, 'frames sampled').toBeGreaterThan(10)
      for (const frame of frames) for (const text of frame.texts) expect(text).toBe(truth)
      // It did arrive: it faded in whole while its characters rose, and no character was ever fainter than the rest.
      expect(Math.min(...frames.map((frame) => frame.lowest))).toBeLessThan(0.5)
      expect(frames.some((frame) => frame.rising)).toBe(true)
      for (const frame of frames) expect(frame.glyphLowest).toBe(1)
      expect(frames.at(-1)?.lowest).toBe(1)
      // A rising character never crosses into the label's box (to within subpixel rounding: the clip sits on its top edge), and the settled figure is never cut off.
      for (const frame of frames) expect(frame.intrusion, 'into the label').toBeLessThan(0.5)
      expect(frames.at(-1)?.clipped, 'settled, past the clip').toBeLessThanOrEqual(0)
    }
    // The AI strip's three figures, arriving one after another.
    const strip = section(page).locator('.stakes-ai')
    const frames = await sampleFigures(page, '#why-it-matters .stakes-ai-figure .stakes-figure > [aria-hidden]', 3000, () =>
      strip.evaluate((node) => {
        node.scrollIntoView({ block: 'center', behavior: 'instant' })
      }),
    )
    const truths = await strip.locator('.stakes-figure > .sr-only').allTextContents()
    expect(frames.length, 'frames sampled').toBeGreaterThan(20)
    for (const frame of frames) expect(frame.texts).toEqual(truths)
    expect(Math.min(...frames.map((frame) => frame.lowest))).toBeLessThan(0.5)
    for (const frame of frames) expect(frame.intrusion, 'into the label').toBeLessThan(0.5)
    expect(frames.at(-1)?.clipped, 'settled, past the clip').toBeLessThanOrEqual(0)
    await expect(strip.locator('.stakes-ai-figure').nth(2)).toHaveAttribute('data-arrived', 'true')
  })

  test('clears the fact leaving before the next one shows: never two at once', async ({ page }) => {
    await page.goto('/')
    await scrollPinned(page, 0.3)
    await expect.poll(() => current(page)).toBe(1)
    await page.waitForTimeout(1000)
    for (const share of [0.5, 0.7, 0.3]) {
      const frames = await page.evaluate(async (value) => {
        const t = document.querySelector<HTMLElement>('#why-it-matters .stakes-track')
        const s = document.querySelector<HTMLElement>('#why-it-matters .stakes-pin')
        if (!t || !s) throw new Error('No stage.')
        window.scrollTo({ top: t.getBoundingClientRect().top + scrollY - Number.parseFloat(getComputedStyle(s).top) + value * (t.offsetHeight - s.offsetHeight), behavior: 'instant' })
        const seen: number[][] = []
        const end = performance.now() + 1000
        while (performance.now() < end) {
          seen.push([...document.querySelectorAll('#why-it-matters .stakes-beat')].map((beat) => Number(getComputedStyle(beat).opacity)))
          await new Promise((resolve) => requestAnimationFrame(resolve))
        }
        return seen
      }, share)
      expect(frames.length).toBeGreaterThan(10)
      // A fact is legible from about a fifth opacity: at no frame are two that visible.
      for (const frame of frames) expect(frame.filter((opacity) => opacity > 0.2).length, frame.join(' ')).toBeLessThanOrEqual(1)
      await page.waitForTimeout(600)
    }
  })

  test('a dot jumps to its fact, by pointer and by keyboard, and tabbing to a source brings its fact on stage', async ({ page }) => {
    await page.goto('/')
    await scrollPinned(page, 0.1)
    await expect.poll(() => current(page)).toBe(0)

    await dots(page).nth(3).click()
    await expect.poll(() => current(page)).toBe(3)
    // The name starts with the figure the dot shows on wide screens (WCAG 2.5.3).
    await expect(dots(page).nth(3)).toHaveAccessibleName('73%, fact 4 of 5')
    await expect(dots(page).nth(1)).toHaveAccessibleName('$20.9B, fact 2 of 5')

    await dots(page).nth(1).focus()
    await page.keyboard.press('Enter')
    await expect.poll(() => current(page)).toBe(1)

    // The source of the last fact, reached with Tab from the fact before, is fully visible on the first frame after it has focus, and the fact it replaces is already gone.
    const beat = (index: number) => `#why-it-matters .stakes-beat:nth-child(${String(index)}) a`
    const seen = await tabInto(page, beat(4), beat(5), '.stakes-beat', 'data-state')
    expect(seen.focused).toBe(true)
    expect(seen.state, 'not yet made active by script').not.toBe('active')
    expect(seen.firstFrame).toBe(1)
    expect(seen.othersFirstFrame).toBe(0)
    await expect.poll(() => current(page)).toBe(4)
    await expect(beats(page).nth(4).getByRole('link')).toBeInViewport()
  })

  test('labels each dot with its figure on wide screens, so the rail reads as a table of contents', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto('/')
    await scrollPinned(page, 0.1)
    const labels = section(page).locator('.stakes-dot-label')
    await expect(labels).toHaveText(['Every week', '$20.9B', 'Under 60 sec', '73%', '$442B'])
    for (const label of await labels.all()) await expect(label).toBeInViewport()
    // Below xl the figures are only in the dots' names.
    await page.setViewportSize({ width: 1024, height: 768 })
    await expect(labels.first()).toHaveCSS('width', '1px')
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

  test('tabbing to a source in another card brings that card into view, its link whole', async ({ page }) => {
    await page.goto('/')
    const row = section(page).locator('.stakes-beats')
    await row.scrollIntoViewIfNeeded()
    await expect.poll(() => current(page)).toBe(0)
    for (const index of [1, 3]) {
      const link = beats(page).nth(index).getByRole('link')
      await link.focus()
      await expect.poll(() => current(page)).toBe(index)
      // The card, and the focused link in it, lie inside the row and the screen.
      await expect.poll(() => link.evaluate((node) => {
        const box = node.getBoundingClientRect()
        const card = node.closest('li')?.getBoundingClientRect()
        return Boolean(card && card.left >= 0 && card.right <= window.innerWidth + 1 && box.left >= 0 && box.right <= window.innerWidth)
      })).toBe(true)
    }
  })

  test('sizes each card to sit its source on the bottom edge, with no card far taller than its words', async ({ page }) => {
    await page.goto('/')
    await section(page).locator('.stakes-beats').scrollIntoViewIfNeeded()
    const spare = await beats(page).evaluateAll((cards) =>
      cards.map((card) => {
        const box = card.getBoundingClientRect()
        const source = card.querySelector('.stakes-sources')?.getBoundingClientRect()
        const label = card.querySelector('.stakes-label')?.getBoundingClientRect()
        return { bottomGap: source ? box.bottom - source.bottom : Infinity, empty: source && label ? source.top - label.bottom : Infinity }
      }),
    )
    for (const card of spare) {
      // The source sits on the card's bottom padding, so the row's cards share one height and one bottom
      // line; the shortest label leaves at most about two and a half lines (20px each) above its source.
      expect(card.bottomGap).toBeLessThanOrEqual(25)
      expect(card.empty).toBeLessThanOrEqual(72)
    }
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

test('the static grid keeps every figure whole under a text spacing override (WCAG 1.4.12)', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.startsWith('phone'), 'The grid of cells is for wider screens.')
  await page.addInitScript(() => {
    window.localStorage.setItem('phishai-motion', 'paused')
  })
  for (const width of [1024, 1280, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    await expect(section(page)).toHaveAttribute('data-layout', 'static')
    await page.addStyleTag({ content: '* { letter-spacing: 0.12em !important; word-spacing: 0.16em !important; line-height: 1.5 !important; }' })
    const cut = await beats(page).evaluateAll((cells) =>
      cells.flatMap((cell) => {
        const figure = cell.querySelector<HTMLElement>('.stakes-figure')
        const box = cell.getBoundingClientRect()
        const text = figure?.getBoundingClientRect()
        // The figure fits its own box and stays inside its cell's padding edge.
        return figure && text && figure.scrollWidth <= figure.clientWidth + 1 && text.right <= box.right ? [] : [figure?.textContent ?? '']
      }),
    )
    expect(cut, `at ${String(width)}px`).toEqual([])
  }
})

test('the three stories end level while closed, and an open one grows on its own', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.startsWith('phone'), 'Side by side from md.')
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await revealAll(page)
  const stories = section(page).locator('.stakes-story')
  await stories.first().scrollIntoViewIfNeeded()
  const bottoms = () => stories.evaluateAll((cards) => cards.map((card) => Math.round(card.getBoundingClientRect().bottom)))
  const buttons = () => stories.evaluateAll((cards) => cards.map((card) => Math.round(card.querySelector('button')?.getBoundingClientRect().top ?? 0)))
  expect(new Set(await bottoms()).size).toBe(1)
  expect(new Set(await buttons()).size).toBe(1)
  await stories.nth(1).getByRole('button', { name: 'Read the story' }).click()
  const [first, open, third] = await bottoms()
  expect(open).toBeGreaterThan(first ?? 0)
  expect(first).toBe(third)
})

test('on a wide, short window the AI strip arrives once it is in plain view', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.startsWith('phone'), 'A window wider than it is tall.')
  await page.setViewportSize({ width: 1920, height: 600 })
  await page.goto('/')
  const strip = section(page).locator('.stakes-ai')
  await strip.waitFor()
  // The strip's top a little above the middle of the screen: in plain view, though a quarter of the width (480px) up from the bottom is far above it.
  await strip.evaluate((node) => {
    window.scrollTo({ top: node.getBoundingClientRect().top + window.scrollY - 260, behavior: 'instant' })
  })
  await expect(strip.locator('.stakes-ai-figure').first()).toHaveAttribute('data-arrived', 'true', { timeout: 5000 })
})

test('tabbing to an AI source brings its figure in at once, so focus never rests on a faded link', async ({ page }) => {
  await page.goto('/')
  const strip = section(page).locator('.stakes-ai')
  await strip.waitFor()
  const third = strip.locator('.stakes-ai-figure').nth(2)
  await expect(third).toHaveAttribute('data-arrived', 'false')
  // Not arrived as focus lands, and fully visible on the first frame painted after.
  const figure = (index: number) => `#why-it-matters .stakes-ai-figure:nth-child(${String(index)} of .stakes-ai-figure) a`
  const seen = await tabInto(page, figure(2), figure(3), '.stakes-ai-figure', 'data-arrived')
  expect(seen.focused).toBe(true)
  expect(seen.state).toBe('false')
  expect(seen.firstFrame).toBe(1)
  await expect(third).toHaveAttribute('data-arrived', 'true')
})

test('the AI strip brings its three figures in one after another, and the voice line lights a part for each', async ({ page }) => {
  await page.goto('/')
  const strip = section(page).locator('.stakes-ai')
  await strip.scrollIntoViewIfNeeded()
  const figures = strip.locator('.stakes-ai-figure')
  await expect(figures.nth(2)).toHaveAttribute('data-arrived', 'true', { timeout: 5000 })
  await expect(strip.locator('.stakes-bar-slot[data-lit="false"]')).toHaveCount(0)
  await expect(figures.nth(2).locator('.stakes-figure > [aria-hidden]')).toHaveText('22,364')
})
