// The landing pictures below the hero, in every look the suite runs (dark and
// light, at 390px and 1280px): the channels illustration loads from the
// site's own origin in a modern format on a pure black panel that matches the
// art; the prism and the envelope scene are drawn, not rendered, on a black
// panel in dark and a light one in light. Every raster on the page ships
// enough pixels for the size it renders at, at 2x and at 3x on phones, and
// the page stays accessible with no sideways scroll. The hero's own pictures
// are covered by hero.spec.ts.
import { expect, test } from '@playwright/test'
import { SOFT_FOCUS_ART } from '../src/features/landing/heroPictures.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

for (const [id, section, panelSelector] of [
  ['channels', 'Training that shows its work', '[data-art="channels"]'],
] as const) {
  test(`the ${id} illustration loads in the "${section}" section`, async ({ page, baseURL }) => {
    await page.goto('/')
    const panel = page.getByRole('region', { name: section }).locator(panelSelector)
    const image = panel.locator(`[data-art="${id}"] picture img, picture img`).first()
    await expect(image).toHaveAttribute('loading', 'lazy')
    // Lazy: it loads once it nears the viewport.
    await panel.scrollIntoViewIfNeeded()
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)

    const source = await image.evaluate((element: HTMLImageElement) => element.currentSrc)
    expect(new URL(source).origin).toBe(new URL(baseURL ?? '').origin)
    // Chromium supports AVIF, so it never falls back to the JPEG.
    expect(source).toMatch(new RegExp(`/${id}-\\d+-[\\w-]+\\.avif$`))

    // The art is drawn on #000000; its panel is the same black in both themes.
    await expect(panel).toHaveCSS('background-color', 'rgb(0, 0, 0)')
    const box = await panel.boundingBox()
    const viewport = page.viewportSize()
    expect(box && viewport && box.x >= 0 && box.x + box.width <= viewport.width).toBe(true)
  })

  test(`the ${id} illustration's sizes hint matches the width it renders at`, async ({ page }) => {
    await page.goto('/')
    const panel = page.getByRole('region', { name: section }).locator(panelSelector)
    await panel.scrollIntoViewIfNeeded()
    const { hinted, rendered } = await panel.locator('picture img').first().evaluate((image: HTMLImageElement) => {
      // The browser's own reading of the hint: the first entry whose media
      // condition matches, its length resolved by laying out a probe.
      const entries = image.sizes.split(',').map((entry) => entry.trim())
      const chosen = entries.find((entry) => !entry.startsWith('(') || matchMedia(entry.slice(0, entry.indexOf(')') + 1)).matches)
      if (chosen === undefined) throw new Error(`No entry of "${image.sizes}" applies.`)
      const length = chosen.startsWith('(') ? chosen.slice(chosen.indexOf(')') + 1).trim() : chosen
      const probe = document.createElement('div')
      probe.style.cssText = `position:absolute;visibility:hidden;width:${length}`
      document.body.append(probe)
      const width = probe.getBoundingClientRect().width
      probe.remove()
      // The laid out width: a transform (the prism tilts with the scroll) changes the box, not the slot.
      return { hinted: width, rendered: Number.parseFloat(getComputedStyle(image).width) }
    })
    // Never smaller (the picture would be soft), and at most a classic
    // scrollbar wider (100vw counts it) so the smaller file is not skipped.
    expect(hinted).toBeGreaterThanOrEqual(rendered - 0.5)
    expect(hinted - rendered).toBeLessThanOrEqual(16)
  })
}

for (const [name, section, panelSelector, drawing, ground] of [
  ['prism', 'One message in. Its red flags out.', '.prism-panel', 'svg.prism-glass', 'panel'],
  // The envelope sits straight on the page in both themes, with no card of its own in either.
  ['envelope scene', 'What PhishAI teaches', '.trace-panel', 'svg.trace-art', 'page'],
] as const) {
  test(`the ${name} is drawn, so it stays sharp at any density, on a ground that suits the theme`, async ({ page }, testInfo) => {
    await page.goto('/')
    const panel = page.getByRole('region', { name: section }).locator(panelSelector)
    await panel.scrollIntoViewIfNeeded()
    await expect(panel.locator('img')).toHaveCount(0)
    await expect(panel.locator(drawing)).toBeVisible()
    const background = await panel.evaluate((element) => getComputedStyle(element).backgroundColor)
    if (ground === 'page') {
      expect(background).toBe('rgba(0, 0, 0, 0)')
      return
    }
    // Black in dark, where it vanishes into the canvas; a light surface in light, beside the airy hero.
    if (testInfo.project.name.includes('dark')) expect(background).toBe('rgb(0, 0, 0)')
    else expect(background).not.toBe('rgb(0, 0, 0)')
  })
}

/**
 * The devices the landing page is sized for: phones at 2x and 3x, a tablet,
 * and laptops and a wide desktop at 2x (no desktop display runs at 3x).
 */
const DENSITIES = [
  { width: 360, height: 780, scale: 3 },
  { width: 390, height: 844, scale: 2 },
  { width: 390, height: 844, scale: 3 },
  { width: 430, height: 932, scale: 3 },
  { width: 768, height: 1024, scale: 2 },
  { width: 1366, height: 657, scale: 2 },
  { width: 1440, height: 900, scale: 2 },
  { width: 1920, height: 1080, scale: 2 },
] as const

for (const { width, height, scale } of DENSITIES) {
  test(`every picture ships the pixels it renders at, at ${String(width)}x${String(height)} and ${String(scale)}x`, async ({ browser }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'One look is enough: pixel density does not depend on the theme.')
    const context = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale, baseURL: testInfo.project.use.baseURL ?? '' })
    const page = await context.newPage()
    await mockApi(page)
    await page.goto('/')
    // Scroll the whole page so every lazy picture loads.
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 400) {
        window.scrollTo(0, y)
        await new Promise((resolve) => setTimeout(resolve, 40))
      }
    })
    const pictures = await page.locator('[data-art] img').evaluateAll(
      async (images: HTMLImageElement[], dpr) =>
        Promise.all(
          images
            .filter((image) => image.getBoundingClientRect().width > 0)
            .map(async (image) => {
              await image.decode().catch(() => undefined)
              // The file's own pixels: the chosen source loaded on its own, without the density srcset implies.
              const probe = new Image()
              probe.src = image.currentSrc
              await probe.decode()
              return {
                art: image.closest('[data-art]')?.getAttribute('data-art') ?? '',
                file: probe.naturalWidth,
                needed: Math.round(image.getBoundingClientRect().width * dpr),
              }
            }),
        ),
      scale,
    )
    expect(pictures.length).toBeGreaterThan(0)
    for (const picture of pictures) {
      if (SOFT_FOCUS_ART.has(picture.art)) continue
      expect(picture.file, `${picture.art} at ${String(width)}px and ${String(scale)}x`).toBeGreaterThanOrEqual(picture.needed * 0.98)
    }
    await context.close()
  })
}

test('the landing page stays accessible and never scrolls sideways with every picture loaded', async ({ page }) => {
  await page.goto('/')
  // The sections below the demo are the page's second chunk: let them arrive first.
  await expect(page.getByRole('region', { name: 'Ready to test your instincts?' })).toBeAttached()
  // Scrolls the whole page, which loads every picture and runs every reveal.
  await expectAccessible(page)
  // Every picture that shows has loaded: the fish, the conduits (one or two copies by width) and the channels.
  const loaded = await page
    .locator('[data-art] img:visible')
    .evaluateAll((images: HTMLImageElement[]) => images.map((image) => image.complete && image.naturalWidth > 0))
  expect(loaded.length).toBeGreaterThanOrEqual(3)
  expect(loaded.every(Boolean)).toBe(true)
  await expectNoHorizontalOverflow(page)
})
