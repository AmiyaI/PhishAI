import { expect, test, type Page } from '@playwright/test'
import { keyFeatures } from '../src/features/landing/content.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi, revealAll } from './support.ts'

// The figures themselves are checked against their sources by scripts/key-features.test.ts.

test.beforeEach(async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
})

const section = (page: Page) => page.locator('#key-features')

test('shows the four figures and six cards of the key features', async ({ page }) => {
  await page.goto('/')
  const region = page.getByRole('region', { name: keyFeatures.heading })
  await region.scrollIntoViewIfNeeded()
  await expect(region.getByRole('heading', { level: 2, name: keyFeatures.heading })).toBeVisible()
  const stats = region.locator('.key-stat')
  await expect(stats).toHaveCount(keyFeatures.stats.length)
  for (const [index, stat] of keyFeatures.stats.entries()) {
    await expect(stats.nth(index).locator('.key-stat-value')).toHaveText(stat.value)
    await expect(stats.nth(index)).toContainText(stat.label)
  }
  const cards = region.locator('.benefit-card')
  await expect(cards).toHaveCount(6)
  for (const [index, item] of keyFeatures.items.entries()) {
    await expect(cards.nth(index).getByRole('heading', { level: 3, name: item.title })).toBeVisible()
  }
})

for (const [width, columns] of [
  [390, 1],
  [768, 2],
  [1366, 3],
  [1920, 3],
] as const) {
  test(`lays the cards out in ${String(columns)} column(s) at ${String(width)}px without overflow or clipped text`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    await revealAll(page)
    await section(page).scrollIntoViewIfNeeded()
    const tops = await section(page)
      .locator('.benefit-card')
      .evaluateAll((cards) => new Set(cards.map((card) => Math.round(card.getBoundingClientRect().top + scrollY))).size)
    expect(tops).toBe(6 / columns)
    const clipped = await section(page).evaluate((root) =>
      [...root.querySelectorAll('.benefit-card, .key-stat')].filter((node) => node.scrollWidth > node.clientWidth || node.scrollHeight > node.clientHeight).length,
    )
    expect(clipped).toBe(0)
    await expectNoHorizontalOverflow(page)
  })
}

for (const width of [390, 768, 1366]) {
  test(`lines up the figures, labels and details of a row of stats at ${String(width)}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/')
    await revealAll(page)
    await section(page).locator('.key-stats').scrollIntoViewIfNeeded()
    const misaligned = await section(page).evaluate((root) => {
      const cells = [...root.querySelectorAll('.key-stat')]
      const top = (cell: Element, part: string) => Math.round(cell.querySelector(part)?.getBoundingClientRect().top ?? Number.NaN)
      // Cells on one row share their top; within a row each part starts at the same height in every cell.
      const rows = new Map<number, Element[]>()
      for (const cell of cells) {
        const key = Math.round(cell.getBoundingClientRect().top)
        rows.set(key, [...(rows.get(key) ?? []), cell])
      }
      return [...rows.values()].flatMap((row) =>
        ['.key-stat-value', '.key-stat-label', '.key-stat-detail'].filter((part) => new Set(row.map((cell) => top(cell, part))).size !== 1),
      )
    })
    expect(misaligned).toEqual([])
  })
}

test('the key features section is accessible', async ({ page }) => {
  await page.goto('/')
  await expectAccessible(page)
})
