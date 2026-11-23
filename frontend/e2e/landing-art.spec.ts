// The landing illustrations, in every look the suite runs (dark and light, at
// 390px and 1280px): both pictures load from the site's own origin in a
// modern format, sit on a pure black panel that matches the art, and leave the
// page accessible with no sideways scroll.
import { expect, test } from '@playwright/test'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

for (const [id, section] of [
  ['tagline', 'What PhishAI teaches'],
  ['channels', 'Training that shows its work'],
] as const) {
  test(`the ${id} illustration loads in the "${section}" section`, async ({ page, baseURL }) => {
    await page.goto('/')
    const panel = page.getByRole('region', { name: section }).locator(`[data-art="${id}"]`)
    const image = panel.locator('img')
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
}

test('the landing page stays accessible and never scrolls sideways with the illustrations loaded', async ({ page }) => {
  await page.goto('/')
  // Scrolls the whole page, which loads both pictures and runs every reveal.
  await expectAccessible(page)
  const loaded = await page
    .locator('[data-art] img')
    .evaluateAll((images: HTMLImageElement[]) => images.map((image) => image.complete && image.naturalWidth > 0))
  expect(loaded).toEqual([true, true])
  await expectNoHorizontalOverflow(page)
})
