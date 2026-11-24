// The landing page's luminous moments in every look the suite runs (dark and
// light, at 390px and 1280px) and at 1440px for the hero: the fish loads first
// and from the site, the primary action is on the first screen, nothing scrolls
// sideways, the background motion stops from its control and never runs under
// reduced motion, and the text that sits on the light keeps WCAG AA contrast,
// measured on the rendered pixels under it.
import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

const hero = (page: Page) => page.getByRole('region', { name: 'Spot phishing without learning it the hard way' })

async function fishLoaded(page: Page) {
  const image = hero(page).locator('[data-art="hero-fish"] img')
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
  return image
}

for (const size of [null, { width: 1440, height: 900 }] as const) {
  test(`the hero leads with the fish and one action on the first screen${size ? ' at 1440 wide' : ''}`, async ({ page, baseURL }, testInfo) => {
    test.skip(size !== null && !testInfo.project.name.startsWith('desktop'), 'The 1440 check is a desktop one.')
    if (size) await page.setViewportSize(size)
    await page.goto('/')
    const image = await fishLoaded(page)
    await expect(image).toHaveAttribute('fetchpriority', 'high')
    const source = await image.evaluate((element: HTMLImageElement) => element.currentSrc)
    expect(new URL(source).origin).toBe(new URL(baseURL ?? '').origin)
    // Chromium supports AVIF, so it never falls back.
    expect(source).toMatch(/\/hero-fish-\d+-[\w-]+\.avif$/)

    const viewport = page.viewportSize()
    if (!viewport) throw new Error('No viewport.')
    // The one primary action is entirely inside the first screen, and nothing else in the hero competes with it.
    const action = hero(page).getByRole('link', { name: 'Try the demo' })
    await expect(action).toBeVisible()
    const box = await action.boundingBox()
    expect(box && box.y >= 0 && box.y + box.height <= viewport.height).toBe(true)
    await expect(hero(page).getByRole('link')).toHaveCount(1)
    // The heading sits on two lines from sm up (three on a phone), never more.
    const lines = await hero(page)
      .getByRole('heading', { level: 1 })
      .evaluate((heading) => Math.round(heading.getBoundingClientRect().height / Number.parseFloat(getComputedStyle(heading).lineHeight)))
    expect(lines).toBeLessThanOrEqual(viewport.width < 640 ? 3 : 2)
    await expectNoHorizontalOverflow(page)
  })
}

test('the hero pictures are fetched at the size they render at', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  for (const selector of ['[data-art="hero-fish"] img', '[data-art="hero-conduits"] img:visible']) {
    const images = hero(page).locator(selector)
    for (const image of await images.all()) {
      const { hinted, rendered } = await image.evaluate((element: HTMLImageElement) => {
        const entries = element.sizes.split(',').map((entry) => entry.trim())
        const chosen = entries.find((entry) => !entry.startsWith('(') || matchMedia(entry.slice(0, entry.lastIndexOf(')') + 1)).matches)
        if (chosen === undefined) throw new Error(`No entry of "${element.sizes}" applies.`)
        const length = chosen.startsWith('(') ? chosen.slice(chosen.lastIndexOf(')') + 1).trim() : chosen
        const probe = document.createElement('div')
        probe.style.cssText = `position:absolute;visibility:hidden;width:${length}`
        document.body.append(probe)
        const width = probe.getBoundingClientRect().width
        probe.remove()
        // The laid out width, which the fish's entrance scale and float do not change.
        return { hinted: width, rendered: Number.parseFloat(getComputedStyle(element).width) }
      })
      // Never smaller (the picture would be soft), and at most a classic scrollbar wider.
      expect(hinted).toBeGreaterThanOrEqual(rendered - 0.5)
      expect(hinted - rendered).toBeLessThanOrEqual(16)
    }
  }
  // The conduits are one file: every copy that shows loads it once.
  const conduits = await hero(page)
    .locator('[data-art="hero-conduits"] img:visible')
    .evaluateAll((images: HTMLImageElement[]) => images.map((image) => image.currentSrc))
  expect(conduits.length).toBeGreaterThan(0)
  expect(new Set(conduits).size).toBe(1)
})

/** The play state of every looping animation in the hero. */
async function loopStates(page: Page): Promise<string[]> {
  return hero(page).evaluate((stage) =>
    stage
      .getAnimations({ subtree: true })
      .filter((animation) => animation.effect?.getTiming().iterations === Number.POSITIVE_INFINITY)
      .map((animation) => animation.playState),
  )
}

test('the background motion pauses and plays from its control, with the mouse or the keyboard', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  const stage = hero(page)
  await expect(stage).toHaveAttribute('data-ambient', 'running')
  const states = await loopStates(page)
  expect(states.length).toBeGreaterThan(10)
  expect(new Set(states)).toEqual(new Set(['running']))

  const pause = stage.getByRole('button', { name: 'Pause background motion' })
  await expect(pause).toBeVisible()
  await pause.click()
  await expect(stage).toHaveAttribute('data-ambient', 'paused')
  await expect.poll(() => loopStates(page)).not.toContain('running')
  // No half lit pulse is left frozen on screen.
  await expect(stage.locator('.hero-pulse').first()).toHaveCSS('visibility', 'hidden')

  const play = stage.getByRole('button', { name: 'Play background motion' })
  await expect(play).toHaveAttribute('aria-pressed', 'true')
  await play.focus()
  await page.keyboard.press('Enter')
  await expect(stage).toHaveAttribute('data-ambient', 'running')
  await expect.poll(() => loopStates(page)).not.toContain('paused')

  // The choice is remembered on the next visit.
  await stage.getByRole('button', { name: 'Pause background motion' }).press('Space')
  await page.reload()
  await expect(hero(page)).toHaveAttribute('data-ambient', 'paused')
})

test('the background motion pauses once the hero is scrolled away', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  await expect(hero(page)).toHaveAttribute('data-ambient', 'running')
  await page.getByRole('region', { name: 'Questions, answered' }).scrollIntoViewIfNeeded()
  await expect(hero(page)).toHaveAttribute('data-ambient', 'paused')
  await page.evaluate(() => {
    window.scrollTo({ top: 0, behavior: 'instant' })
  })
  await expect(hero(page)).toHaveAttribute('data-ambient', 'running')
})

test('nothing moves under reduced motion: the hero simply appears', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await fishLoaded(page)
  const stage = hero(page)
  await expect(stage).toHaveAttribute('data-ambient', 'paused')
  // Nothing loops, so there is nothing to pause.
  await expect(stage.getByRole('button', { name: /background motion/ })).toHaveCount(0)
  expect(await loopStates(page)).toEqual([])
  // Every entrance is a plain fade: once it ends nothing in the hero carries a transform.
  await expect
    .poll(() => stage.evaluate((element) => element.getAnimations({ subtree: true }).filter((animation) => animation.playState === 'running').length))
    .toBe(0)
  const transformed = await stage.evaluate((element) =>
    [...element.querySelectorAll('.hero-float, .hero-enter-fish, .hero-enter-rise, .hero-enter')].filter(
      (node) => getComputedStyle(node).transform !== 'none',
    ).length,
  )
  expect(transformed).toBe(0)
  await expect(stage.locator('.hero-pulse').first()).toHaveCSS('opacity', '0')
})

test('the prism labels its rays as the tagline lights, and holds still under reduced motion', async ({ page }) => {
  await page.goto('/')
  const section = page.getByRole('region', { name: 'What PhishAI teaches' })
  const chips = section.locator('.prism-chip')
  await expect(chips.first()).toHaveAttribute('data-active', 'false')
  await section.locator('.prism-stage').scrollIntoViewIfNeeded()
  await page.mouse.wheel(0, 600)
  await expect(chips.last()).toHaveAttribute('data-active', 'true')
  const image = section.locator('[data-art="prism"] img')
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
  await expect(section.locator('.prism-stage')).toHaveCSS('background-color', 'rgb(0, 0, 0)')

  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.getByRole('region', { name: 'What PhishAI teaches' }).locator('.prism-chip').first()).toHaveCSS('opacity', '1')
  await expect(page.locator('.prism-rig')).toHaveCSS('transform', 'none')
})

/** Relative luminance (WCAG 2.x) of an sRGB colour. */
function luminance([r, g, b]: readonly number[]): number {
  const channel = (value = 0) => {
    const c = value / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)
}

function contrast(a: readonly number[], b: readonly number[]): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return ((light ?? 0) + 0.05) / ((dark ?? 0) + 0.05)
}

/**
 * The worst contrast between a text and the ground actually painted under it:
 * the text is made invisible, its content box (inside any padding, where the
 * glyphs are) is captured, and every pixel is compared with the text colour at
 * that point. `colours` is one colour, or for gradient text its start and end:
 * the hero heading runs left to right across its box (design rules B5).
 */
async function worstContrast(page: Page, text: Locator, colours: readonly (readonly number[])[]): Promise<number> {
  await text.scrollIntoViewIfNeeded()
  // Resolved once: hidden text no longer matches a role or text locator.
  const element = await text.elementHandle()
  const inset = await element.evaluate((node: HTMLElement) => {
    node.style.setProperty('color', 'transparent', 'important')
    node.style.setProperty('background-image', 'none', 'important')
    for (const child of node.querySelectorAll<HTMLElement>('*')) child.style.setProperty('visibility', 'hidden', 'important')
    const style = getComputedStyle(node)
    const side = (name: string) => Number.parseFloat(style.getPropertyValue(`padding-${name}`)) + Number.parseFloat(style.getPropertyValue(`border-${name}-width`))
    return { top: side('top'), right: side('right'), bottom: side('bottom'), left: side('left') }
  })
  const outer = await element.boundingBox()
  if (!outer) throw new Error('The text has no box.')
  const box = {
    x: outer.x + inset.left,
    y: outer.y + inset.top,
    width: outer.width - inset.left - inset.right,
    height: outer.height - inset.top - inset.bottom,
  }
  const shot = await page.screenshot({ clip: box, animations: 'disabled' })
  await element.evaluate((node: HTMLElement) => {
    node.style.removeProperty('color')
    node.style.removeProperty('background-image')
    for (const child of node.querySelectorAll<HTMLElement>('*')) child.style.removeProperty('visibility')
  })
  await element.dispose()
  // Decoded in a blank page, outside the site and its policy: each column's distinct colours.
  const decoder = await page.context().newPage()
  const columns = await decoder.evaluate(async (data) => {
    const image = new Image()
    image.src = `data:image/png;base64,${data}`
    await image.decode()
    const canvas = new OffscreenCanvas(image.width, image.height)
    const context = canvas.getContext('2d')
    if (!context) throw new Error('No canvas.')
    context.drawImage(image, 0, 0)
    const { data: rgba } = context.getImageData(0, 0, image.width, image.height)
    return Array.from({ length: image.width }, (_, x) => {
      const unique = new Set<number>()
      for (let y = 0; y < image.height; y++) {
        const at = (y * image.width + x) * 4
        unique.add(((rgba[at] ?? 0) << 16) | ((rgba[at + 1] ?? 0) << 8) | (rgba[at + 2] ?? 0))
      }
      return [...unique].map((value) => [(value >> 16) & 255, (value >> 8) & 255, value & 255])
    })
  }, shot.toString('base64'))
  await decoder.close()
  const [from = [0, 0, 0], to = from] = colours
  const name = await text.textContent()
  // The text box of the heading is the gradient's box; the content box starts at its left edge.
  const worst = Math.min(
    ...columns.flatMap((pixels, x) => {
      const t = columns.length > 1 ? x / (columns.length - 1) : 0
      const colour = from.map((channel, index) => channel + ((to[index] ?? channel) - channel) * t)
      return pixels.map((pixel) => contrast(pixel, colour))
    }),
  )
  // Recorded in the report, so the measured ratios can be read without rerunning.
  test.info().annotations.push({ type: 'contrast', description: `${(name ?? '').trim().slice(0, 32)}: ${worst.toFixed(2)}` })
  return worst
}

async function colourOf(text: Locator, property: 'color' | '--hero-from' | '--hero-to' = 'color'): Promise<number[]> {
  const value = await text.evaluate((element, name) => {
    const probe = document.createElement('span')
    probe.style.color = name === 'color' ? getComputedStyle(element).color : getComputedStyle(element).getPropertyValue(name)
    element.append(probe)
    const resolved = getComputedStyle(probe).color
    probe.remove()
    return resolved
  }, property)
  const channels = value.match(/[\d.]+/g)?.map(Number) ?? []
  return channels.slice(0, 3)
}

test('the text on the light keeps WCAG AA contrast against what is painted under it', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  // Wait for the entrance to finish; the loops are measured at their brightest (animations disabled).
  await page.waitForTimeout(1600)
  const stage = hero(page)
  const heading = stage.getByRole('heading', { level: 1 })
  const headingColours = [await colourOf(heading, '--hero-from'), await colourOf(heading, '--hero-to')]
  // Large text: 3:1. Running text: 4.5:1.
  expect(await worstContrast(page, heading, headingColours)).toBeGreaterThanOrEqual(3)
  const subheading = stage.getByText('Practice on realistic emails', { exact: false })
  expect(await worstContrast(page, subheading, [await colourOf(subheading)])).toBeGreaterThanOrEqual(4.5)
  const reassurance = stage.getByText('Free to try. No account needed.')
  expect(await worstContrast(page, reassurance, [await colourOf(reassurance)])).toBeGreaterThanOrEqual(4.5)

  const cta = page.getByRole('region', { name: 'Ready to test your instincts?' })
  await cta.scrollIntoViewIfNeeded()
  await page.waitForTimeout(900)
  const ctaHeading = cta.getByRole('heading', { level: 2 })
  expect(await worstContrast(page, ctaHeading, [await colourOf(ctaHeading)])).toBeGreaterThanOrEqual(3)
  const body = cta.getByText('Start with the demo.', { exact: false })
  expect(await worstContrast(page, body, [await colourOf(body)])).toBeGreaterThanOrEqual(4.5)

  const flags = page.getByRole('list', { name: 'The red flags a scam leaves' })
  await flags.scrollIntoViewIfNeeded()
  await page.mouse.wheel(0, 600)
  const flag = flags.getByText('Suspicious link')
  await expect(flags.locator('.prism-chip').last()).toHaveAttribute('data-active', 'true')
  await page.waitForTimeout(400)
  expect(await worstContrast(page, flag, [await colourOf(flag)])).toBeGreaterThanOrEqual(4.5)
})

test('the page stays accessible with the luminous moments rendered', async ({ page }) => {
  await page.goto('/')
  await fishLoaded(page)
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
})
