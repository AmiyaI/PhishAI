import { expect, test, type Locator, type Page } from '@playwright/test'
import { expectAccessible, mockApi } from './support.ts'

// The demo is one unit: channel tabs, progress, the scenario in its frame and the two
// answer buttons. On a laptop it must be on screen whole, without scrolling the page.
const LAPTOPS = [
  { width: 1366, height: 657 },
  { width: 1440, height: 900 },
  { width: 1512, height: 982 },
  { width: 1920, height: 1080 },
] as const

const CHANNELS = [
  { tab: 'Email', article: /^Email:/, frame: '[data-frame="mail-toolbar"]' },
  { tab: 'Phone call', article: /^Incoming call from/, frame: '[data-frame="call-controls"]' },
  { tab: 'Website', article: /^Website:/, frame: '[data-frame="browser-bar"]' },
] as const

/** Where to write the review screenshots, when asked (DEMO_SHOTS=<folder>). */
const SHOTS = process.env.DEMO_SHOTS

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

async function expectInViewport(page: Page, target: Locator, what: string) {
  const viewport = page.viewportSize()
  if (!viewport) throw new Error('no viewport')
  await expect
    .poll(
      async () => {
        const box = await target.boundingBox()
        if (!box) return `${what}: not rendered`
        const inside = box.x >= 0 && box.y >= 0 && box.x + box.width <= viewport.width && box.y + box.height <= viewport.height
        return inside ? 'inside' : `${what}: ${JSON.stringify(box)} outside ${String(viewport.width)}x${String(viewport.height)}`
      },
      { message: what },
    )
    .toBe('inside')
}

/**
 * Where the hero's "Try the demo" action lands (/#demo, below the floating
 * header by the anchor's scroll margin; the CTA test below checks it does),
 * then a channel. No other scrolling: that landing spot is what has to fit.
 */
async function openUnit(page: Page, tab: string) {
  await page.goto('/', { waitUntil: 'load' })
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  // The landing page is a chunk of its own: wait for it and its scenarios, choose the channel, then go to the demo.
  await expect(demo.getByText('Scenario 1 of 5')).toBeVisible()
  await demo.getByRole('tab', { name: tab }).click()
  await expect(async () => {
    await page.evaluate(() => {
      document.getElementById('demo')?.scrollIntoView({ behavior: 'instant' })
    })
    expect(await page.evaluate(() => Math.round(document.getElementById('demo')?.getBoundingClientRect().top ?? -1))).toBe(96)
  }).toPass()
  const unit = demo.locator('[data-demo-unit]')
  return { demo, unit }
}

test('the hero\'s action brings the visitor to the demo, just below the floating header', async ({ page }, info) => {
  test.skip(info.project.name !== 'desktop-dark', 'One look is enough.')
  // Instant, so the check reads where the page lands rather than a frame of the glide.
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 1366, height: 657 })
  await page.goto('/')
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' }).getByText('Scenario 1 of 5')).toBeVisible()
  await page.getByRole('region', { name: 'Spot phishing without learning it the hard way' }).getByRole('link', { name: 'Try the demo' }).click()
  await expect(page).toHaveURL(/#demo$/)
  await expect.poll(() => page.evaluate(() => Math.round(document.getElementById('demo')?.getBoundingClientRect().top ?? -1))).toBe(96)
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await expectInViewport(page, demo.getByRole('heading', { level: 2, name: 'Phishing or legitimate?' }), 'heading')
  await expectInViewport(page, demo.getByRole('button', { name: 'Phishing' }), 'Phishing button')
})

test.describe('laptop viewports', () => {
  test.skip(({ isMobile }) => isMobile, 'Phones keep the natural page scroll; see the phone test below.')

  for (const size of LAPTOPS) {
    for (const channel of CHANNELS) {
      test(`demo fits ${String(size.width)}x${String(size.height)}: ${channel.tab}`, async ({ page }, info) => {
        await page.setViewportSize(size)
        const { demo } = await openUnit(page, channel.tab)
        const article = demo.getByRole('article', { name: channel.article })
        await expect(article).toBeVisible()
        await expect(demo.getByText('Scenario 1 of 5')).toBeVisible()
        await expect(article.locator(channel.frame)).toHaveCount(1)

        await expectInViewport(page, demo.getByRole('heading', { level: 2, name: 'Phishing or legitimate?' }), 'heading')
        await expectInViewport(page, demo.getByRole('tablist', { name: 'Channel' }), 'channel tabs')
        await expectInViewport(page, demo.getByText('Scenario 1 of 5'), 'progress')
        await expectInViewport(page, article, 'scenario frame')
        await expectInViewport(page, demo.getByRole('button', { name: 'Phishing' }), 'Phishing button')
        await expectInViewport(page, demo.getByRole('button', { name: 'Legitimate' }), 'Legitimate button')

        // Nothing sits on top of the answer buttons (the floating site header, for one).
        const covered = await demo.getByRole('button', { name: 'Phishing' }).evaluate((button) => {
          const box = button.getBoundingClientRect()
          return !button.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
        })
        expect(covered).toBe(false)

        if (SHOTS && [1366, 1920].includes(size.width)) {
          const theme = info.project.name.includes('dark') ? 'dark' : 'light'
          const name = channel.tab === 'Phone call' ? 'phone' : channel.tab.toLowerCase()
          await page.screenshot({ path: `${SHOTS}/demo-${name}-${theme}-${String(size.width)}x${String(size.height)}.png`, animations: 'disabled' })
        }
      })
    }
  }

  test('a long message scrolls inside its frame, which is a named tab stop', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 657 })
    const { demo } = await openUnit(page, 'Email')
    const body = demo.getByRole('region', { name: 'Message' })
    await expect(body).toHaveAttribute('tabindex', '0')
    await body.focus()
    await expect(body).toBeFocused()
    const scrolled = await body.evaluate((node) => {
      node.scrollTop = node.scrollHeight
      return node.scrollTop > 0
    })
    expect(scrolled).toBe(true)
    // Scrolling the frame never moves the page, and the answer stays reachable.
    await expectInViewport(page, demo.getByRole('button', { name: 'Phishing' }), 'Phishing button')
    await expectAccessible(page)
  })
})

test.describe('phones', () => {
  test.skip(({ isMobile }) => !isMobile, 'Phones only.')

  for (const channel of CHANNELS) {
    test(`answer buttons stay reachable: ${channel.tab}`, async ({ page }, info) => {
      const { demo } = await openUnit(page, channel.tab)
      const article = demo.getByRole('article', { name: channel.article })
      await expect(article).toBeVisible()
      // Part way through the scenario the buttons ride the bottom edge of the screen.
      await article.evaluate((node) => {
        const box = node.getBoundingClientRect()
        window.scrollBy(0, box.top + Math.min(box.height / 2, 120) - 120)
      })
      await expectInViewport(page, demo.getByRole('button', { name: 'Phishing' }), 'Phishing button')
      await expectInViewport(page, demo.getByRole('button', { name: 'Legitimate' }), 'Legitimate button')
      // Keyboard focus is never trapped on them: Tab moves on to whatever follows.
      await demo.getByRole('button', { name: 'Legitimate' }).focus()
      await page.keyboard.press('Tab')
      await expect(demo.getByRole('button', { name: 'Legitimate' })).not.toBeFocused()

      if (SHOTS) {
        const theme = info.project.name.includes('dark') ? 'dark' : 'light'
        const name = channel.tab === 'Phone call' ? 'phone' : channel.tab.toLowerCase()
        await openUnit(page, channel.tab)
        await page.screenshot({ path: `${SHOTS}/demo-${name}-${theme}-390x844.png`, animations: 'disabled' })
      }
    })
  }
})

test('the browser frame shows a padlock only for an https address', async ({ page }) => {
  const { demo } = await openUnit(page, 'Website')
  const article = demo.getByRole('article', { name: /^Website:/ })
  const address = (await article.locator('[data-address]').first().textContent()) ?? ''
  await expect(article.locator('[data-padlock]')).toHaveCount(/^https:\/\//i.test(address) ? 1 : 0)
  // The frame is a picture: nothing in it links, types or submits.
  await expect(article.locator('a, form, input, textarea, button')).toHaveCount(0)
})
