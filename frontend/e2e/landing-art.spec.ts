// The landing pictures below the hero, in every look the suite runs (dark and
// light, at 390px and 1280px): the channels illustration and the prism load
// from the site's own origin in a modern format, sit on a pure black panel
// that matches the art, and leave the page accessible with no sideways scroll.
// The hero's own pictures are covered by hero.spec.ts.
import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

for (const [id, section, panelSelector] of [
  ['prism', 'One message in. Its red flags out.', '.prism-panel'],
  ['trace-envelope', 'What PhishAI teaches', '.trace-panel'],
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

test('the landing page stays accessible and never scrolls sideways with every picture loaded', async ({ page }) => {
  await page.goto('/')
  // Scrolls the whole page, which loads every picture and runs every reveal.
  await expectAccessible(page)
  // Every picture that shows has loaded: the fish, the conduits (one or two copies by width), the channels and the prism.
  const loaded = await page
    .locator('[data-art] img:visible')
    .evaluateAll((images: HTMLImageElement[]) => images.map((image) => image.complete && image.naturalWidth > 0))
  expect(loaded.length).toBeGreaterThanOrEqual(4)
  expect(loaded.every(Boolean)).toBe(true)
  await expectNoHorizontalOverflow(page)
})
