// The landing pictures below the hero, in every look the suite runs (dark and
// light, at 390px and 1280px): the channels illustration loads from the
// site's own origin in a modern format on a pure black panel that matches the
// art; the prism is the glass fish, a render with transparency, on a black
// panel in dark and a light one in light, its beam and rays meeting its real
// edges; the envelope scene is drawn. Every raster on the page ships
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
  ['channels', 'Key features', '[data-art="channels"]'],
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

test('the envelope scene is drawn, so it stays sharp at any density, straight on the page in both themes', async ({ page }) => {
  await page.goto('/')
  const panel = page.getByRole('region', { name: 'What PhishAI teaches' }).locator('.trace-panel')
  await panel.scrollIntoViewIfNeeded()
  await expect(panel.locator('img')).toHaveCount(0)
  await expect(panel.locator('svg.trace-art')).toBeVisible()
  // No card of its own in either theme.
  expect(await panel.evaluate((element) => getComputedStyle(element).backgroundColor)).toBe('rgba(0, 0, 0, 0)')
})

const PRISM = 'One message in. Its red flags out.'

test('the prism is the glass fish, a render with real transparency, on the black panel in dark and a light one in light', async ({ page, baseURL }, testInfo) => {
  await page.goto('/')
  const panel = page.getByRole('region', { name: PRISM }).locator('.prism-panel')
  const image = panel.locator('.prism-object picture img')
  await expect(image).toHaveAttribute('loading', 'lazy')
  await panel.scrollIntoViewIfNeeded()
  await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
  const source = await image.evaluate((element: HTMLImageElement) => element.currentSrc)
  expect(new URL(source).origin).toBe(new URL(baseURL ?? '').origin)
  expect(source).toMatch(/\/prism-fish-\d+-[\w-]+\.avif$/)
  const background = await panel.evaluate((element) => getComputedStyle(element).backgroundColor)
  if (testInfo.project.name.includes('dark')) expect(background).toBe('rgb(0, 0, 0)')
  else expect(background).not.toBe('rgb(0, 0, 0)')
})

for (const [width, height] of [
  [390, 844],
  [768, 1024],
  [1366, 657],
  [1440, 900],
  [1920, 1080],
] as const) {
  test(`the light enters and leaves the glass fish on its own edges and every ray lands on its label at ${String(width)}px`, async ({ page }, testInfo) => {
    test.skip(!testInfo.project.name.startsWith('desktop-dark'), 'Geometry does not depend on the theme; the sizes are set here.')
    await page.setViewportSize({ width, height })
    await page.goto('/')
    const panel = page.getByRole('region', { name: PRISM }).locator('.prism-panel')
    await panel.evaluate((element) => {
      element.scrollIntoView({ block: 'center', behavior: 'instant' })
    })
    await expect(panel.locator('.prism-ray')).toHaveCount(4)
    const image = panel.locator('.prism-object picture img')
    await expect.poll(() => image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth)).toBeGreaterThan(0)
    const result = await panel.evaluate(async (element) => {
      const origin = element.getBoundingClientRect()
      const img = element.querySelector<HTMLImageElement>('.prism-object picture img')
      if (!img) throw new Error('No fish.')
      await img.decode()
      const box = img.getBoundingClientRect()
      // The glass's own opacity around a point of the panel, read from the picture's pixels.
      const canvas = document.createElement('canvas')
      canvas.width = img.naturalWidth
      canvas.height = img.naturalHeight
      const context = canvas.getContext('2d')
      if (!context) throw new Error('No canvas.')
      context.drawImage(img, 0, 0)
      const opacityNear = (x: number, y: number) => {
        const px = ((x + origin.left - box.left) / box.width) * canvas.width
        const py = ((y + origin.top - box.top) / box.height) * canvas.height
        const reach = Math.max(2, Math.round(canvas.width * 0.012))
        const data = context.getImageData(Math.round(px) - reach, Math.round(py) - reach, reach * 2 + 1, reach * 2 + 1).data
        let most = 0
        for (let index = 3; index < data.length; index += 4) most = Math.max(most, data[index] ?? 0)
        return most / 255
      }
      const point = (path: SVGPathElement, at: number) => path.getPointAtLength(at * path.getTotalLength())
      const beam = element.querySelector<SVGPathElement>('.prism-beam')
      const rays = [...element.querySelectorAll<SVGPathElement>('.prism-ray')]
      const marks = [...element.querySelectorAll('.prism-flag-mark')]
      if (!beam) throw new Error('No beam.')
      const entry = point(beam, 1)
      return {
        entry: opacityNear(entry.x, entry.y),
        exits: rays.map((ray) => {
          const start = point(ray, 0)
          return opacityNear(start.x, start.y)
        }),
        misses: rays.map((ray, index) => {
          const end = point(ray, 1)
          const mark = marks[index]?.getBoundingClientRect()
          if (!mark) return Infinity
          return Math.hypot(end.x - (mark.left - origin.left - 4), end.y - (mark.top - origin.top + mark.height / 2))
        }),
      }
    })
    // The beam ends, and every ray starts, on the glass itself, not in the empty space round it.
    expect(result.entry).toBeGreaterThan(0.25)
    for (const exit of result.exits) expect(exit).toBeGreaterThan(0.25)
    for (const miss of result.misses) expect(miss).toBeLessThan(2)
    await expectNoHorizontalOverflow(page)
  })
}

test('the glass holds still, so the light always meets it where it was measured', async ({ page }, testInfo) => {
  test.skip(!testInfo.project.name.startsWith('desktop-dark'), 'Motion does not depend on the theme.')
  await page.goto('/')
  const panel = page.getByRole('region', { name: PRISM }).locator('.prism-panel')
  await panel.evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  await expect(panel.locator('.prism-ray')).toHaveCount(4)
  const glass = panel.locator('.prism-object')
  // Nothing moves the fish or anything round it: no animation of a transform anywhere in the glass.
  const moving = await glass.evaluate((element) =>
    element
      .getAnimations({ subtree: true })
      .filter((animation) => animation.playState === 'running')
      .filter((animation) => {
        const effect = animation.effect
        return effect instanceof KeyframeEffect && effect.getKeyframes().some((frame) => 'transform' in frame || 'translate' in frame || 'rotate' in frame)
      }).length,
  )
  expect(moving).toBe(0)
  // And the picture sits in the same place against the panel over two seconds.
  const place = () => panel.evaluate((element) => {
    const img = element.querySelector('.prism-object img')?.getBoundingClientRect()
    const origin = element.getBoundingClientRect()
    return img ? [img.left - origin.left, img.top - origin.top] : [Number.NaN, Number.NaN]
  })
  const before = await place()
  await page.waitForTimeout(2000)
  const after = await place()
  expect(Math.hypot((after[0] ?? 0) - (before[0] ?? 0), (after[1] ?? 0) - (before[1] ?? 0))).toBeLessThan(0.5)
})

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
    // Scroll the whole page so every lazy picture loads. At once: the page scrolls smoothly, and Chrome 161 would
    // still be near the top when the pictures are measured.
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 400) {
        window.scrollTo({ top: y, behavior: 'instant' })
        await new Promise((resolve) => setTimeout(resolve, 40))
      }
    })
    /** Every picture on the page: the file the browser chose, its own pixel width, and the pixels it covers. */
    const measure = () =>
      page.locator('[data-art] img').evaluateAll(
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
                  source: image.currentSrc,
                  file: probe.naturalWidth,
                  needed: Math.round(image.getBoundingClientRect().width * dpr),
                }
              }),
          ),
        scale,
      )
    const check = (pictures: Awaited<ReturnType<typeof measure>>, format: string) => {
      expect(pictures.length).toBeGreaterThan(0)
      for (const picture of pictures) {
        if (SOFT_FOCUS_ART.has(picture.art)) continue
        expect(picture.file, `${picture.art} at ${String(width)}px and ${String(scale)}x, ${format}`).toBeGreaterThanOrEqual(picture.needed * 0.98)
      }
    }
    check(await measure(), 'AVIF')
    // A browser without AVIF: take the AVIF sources away, and every picture falls back to its WebP (or the hero's
    // PNG), which must be as sharp.
    await page.locator('[data-art] picture source[type="image/avif"]').evaluateAll((sources) => {
      for (const source of sources) source.remove()
    })
    await expect.poll(() => page.locator('[data-art] img').evaluateAll((images: HTMLImageElement[]) => images.filter((image) => image.getBoundingClientRect().width > 0).every((image) => image.currentSrc !== '' && !image.currentSrc.endsWith('.avif') && image.complete))).toBe(true)
    check(await measure(), 'without AVIF')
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
