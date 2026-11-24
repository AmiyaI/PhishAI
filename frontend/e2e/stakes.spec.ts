import { expect, test } from '@playwright/test'
import { expectNoHorizontalOverflow, mockApi } from './support.ts'

test.beforeEach(async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
})

// B1: no word alone on a line. A short figure stays on one line, so the figures of a row share a top and their labels line up (768 was the failing width).
for (const width of [768, 900, 1024, 1366, 1920]) {
  test(`stakes figures stay on one line and line up in a row at ${String(width)}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    const figures = page.locator('#why-it-matters .stakes-figure')
    await expect(figures).toHaveCount(8)
    const boxes = await figures.evaluateAll((nodes) =>
      nodes.map((node) => {
        const box = node.getBoundingClientRect()
        const line = Number.parseFloat(getComputedStyle(node).lineHeight)
        return { top: Math.round(box.top + scrollY), height: box.height, line, overflows: node.scrollWidth > node.clientWidth }
      }),
    )
    for (const box of boxes) {
      expect(box.height, 'a figure is a single line').toBeLessThanOrEqual(box.line + 1)
      expect(box.overflows, 'a figure fits its cell').toBe(false)
    }
    // The first four figures sit two by two: each pair shares a top, so their labels start together.
    expect(Math.abs((boxes[0]?.top ?? 0) - (boxes[1]?.top ?? 1))).toBeLessThanOrEqual(1)
    expect(Math.abs((boxes[2]?.top ?? 0) - (boxes[3]?.top ?? 1))).toBeLessThanOrEqual(1)
    await expectNoHorizontalOverflow(page)
  })
}

test('the cases row shows a scrollbar when it scrolls and is a named tab stop only then', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  const row = page.locator('#why-it-matters .stakes-stories-scroll')
  await row.scrollIntoViewIfNeeded()
  await expect(row).toHaveAttribute('tabindex', '0')
  await expect(row).toHaveAccessibleName('It has already happened')
  expect(await row.evaluate((node) => getComputedStyle(node).scrollbarWidth)).not.toBe('none')
  await row.focus()
  const before = await row.evaluate((node) => node.scrollLeft)
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => row.evaluate((node) => node.scrollLeft)).toBeGreaterThan(before)

  await page.setViewportSize({ width: 1366, height: 800 })
  await expect(row).not.toHaveAttribute('tabindex', '0')
})
