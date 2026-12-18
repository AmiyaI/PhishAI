// The envelope scene in a real browser that has no scroll driven animations
// (Firefox, with them switched off: the firefox-no-scroll-timeline project).
// There the hook (with its line), the envelope and the ring wait, held, until
// the scene scrolls into view, then play once to the end: hooked and tugged.
// Paused, they show it at once.
import { expect, test, type Page } from '@playwright/test'
import { mockApi } from './support.ts'

/** No displacement: no transform, or the identity a finished animation leaves. */
const AT_REST = /^(?:none|matrix\(1, 0, 0, 1, 0, 0\))$/

const scene = (page: Page) => page.getByRole('region', { name: 'What PhishAI teaches' }).locator('.trace-scene')

/** The play state of the scene's drawn layers' animations, by layer. */
function layers(page: Page) {
  return scene(page).evaluate((element) =>
    ['.trace-hook', '.trace-envelope', '.trace-ring'].map((selector) => {
      const [animation] = element.querySelector(selector)?.getAnimations() ?? []
      return { selector, name: animation ? (animation as CSSAnimation).animationName : null, state: animation?.playState ?? null }
    }),
  )
}

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test('without scroll timelines the envelope scene waits, then plays once as it scrolls into view', async ({ page }) => {
  await page.goto('/')
  expect(await page.evaluate(() => CSS.supports('animation-timeline: view()'))).toBe(false)
  // The section arrives with the page's second chunk once the page has loaded; until it is in view nothing plays.
  await expect(scene(page)).toHaveCount(1)
  await expect(scene(page)).toHaveAttribute('data-revealed', 'false')
  const held = await layers(page)
  expect(held.map((layer) => layer.state)).toEqual(['paused', 'paused', 'paused'])
  expect(held.map((layer) => layer.name)).toEqual(['trace-hook', 'trace-tug', 'trace-ring'])

  await scene(page).evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  await expect(scene(page)).toHaveAttribute('data-revealed', 'true')
  await expect.poll(async () => (await layers(page)).map((layer) => layer.state)).toEqual(['finished', 'finished', 'finished'])
  // It ends in the composed scene: the hook at rest on the seal, the envelope tugged up, the ring drawn.
  await expect(scene(page).locator('.trace-hook')).toHaveCSS('transform', AT_REST)
  await expect(scene(page).locator('.trace-ring')).toHaveCSS('opacity', '1')
})

test('without scroll timelines and paused, the envelope scene shows its composed state at once', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await scene(page).evaluate((element) => {
    element.scrollIntoView({ block: 'center', behavior: 'instant' })
  })
  expect((await layers(page)).map((layer) => layer.state)).toEqual([null, null, null])
  await expect(scene(page).locator('.trace-hook')).toHaveCSS('transform', AT_REST)
})

test('without scroll timelines why this matters shows every fact at once, in its compact grid, nothing pinned', async ({ page }) => {
  await page.goto('/')
  const section = page.locator('#why-it-matters')
  await section.scrollIntoViewIfNeeded()
  await expect(section).toHaveAttribute('data-layout', 'static')
  const beats = section.locator('.stakes-beat')
  await expect(beats).toHaveCount(5)
  for (const beat of await beats.all()) {
    await beat.scrollIntoViewIfNeeded()
    await expect(beat).toBeVisible()
    await expect(beat).toHaveCSS('opacity', '1')
  }
  expect(await section.locator('.stakes-pin').evaluate((node) => getComputedStyle(node).position)).not.toBe('sticky')
})
