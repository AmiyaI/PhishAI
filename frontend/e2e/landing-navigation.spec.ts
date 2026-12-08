import { expect, test, type Page, type Route } from '@playwright/test'
import { E2E_API_URL } from './env.ts'
import { expectAccessible, mockApi } from './support.ts'

/*
 * The sections after the hero are a chunk of their own (LandingPage.tsx). These are the
 * ways a visitor reaches them: a link to one of them, Back and Forward, a reload, and a
 * chunk that fails or is slow to arrive.
 */

const CHUNK = /\/assets\/BelowTheFold-[\w-]+\.js$/
const HERO = 'Spot phishing without learning it the hard way'
/** The anchors' scroll margin (6rem), which keeps a section below the floating header. */
const MARGIN = 96

test.beforeEach(async ({ page }) => {
  await mockApi(page)
  // Instant scrolling, so each check reads where the page lands rather than a frame of a glide.
  await page.emulateMedia({ reducedMotion: 'reduce' })
})

/** Waits until the page has stopped moving for a moment, and returns where it rests. */
async function restingScroll(page: Page): Promise<number> {
  let last = -1
  let still = 0
  for (let step = 0; step < 60 && still < 4; step++) {
    const y = await page.evaluate(() => Math.round(window.scrollY))
    still = Math.abs(y - last) <= 1 ? still + 1 : 0
    last = y
    await page.waitForTimeout(250)
  }
  return last
}

/** Where a section rests relative to the top of the screen, or 'at the end' when the page cannot scroll further. */
async function sectionTop(page: Page, id: string) {
  await restingScroll(page)
  return page.evaluate((target) => {
    const element = document.getElementById(target)
    if (!element) return 'missing'
    const atEnd = window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1
    const top = Math.round(element.getBoundingClientRect().top)
    return atEnd && top > 96 ? 'at the end' : top
  }, id)
}

test.describe('a failed chunk', () => {
  for (const path of ['/', '/#demo']) {
    test(`keeps the hero and offers to try again: ${path}`, async ({ page }) => {
      let fail = true
      await page.route(CHUNK, (route: Route) => (fail ? route.abort('failed') : route.fallback()))
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
      const note = page.getByRole('alert').filter({ hasText: 'The rest of the page did not load' })
      await expect(note).toBeVisible()
      // Not the route's error page: only the missing sections are replaced.
      await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toHaveCount(0)
      await expect(note.getByRole('button', { name: 'Reload the page' })).toBeVisible()
      await expectAccessible(page)

      fail = false
      await note.getByRole('button', { name: 'Try again' }).click()
      await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
      await expect(note).toHaveCount(0)
      await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
    })
  }

  test('reloading the page brings the sections back', async ({ page }) => {
    let fail = true
    await page.route(CHUNK, (route: Route) => (fail ? route.abort('failed') : route.fallback()))
    await page.goto('/')
    const note = page.getByRole('alert').filter({ hasText: 'The rest of the page did not load' })
    await expect(note).toBeVisible()
    fail = false
    await note.getByRole('button', { name: 'Reload the page' }).click()
    await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
  })
})

test('a malformed fragment does not break the page', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/#%')
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'This page did not load properly' })).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
  expect(errors).toEqual([])
})

test.describe('links to a section land on it', () => {
  // The demo's scenarios arrive after the sections do, as on a real connection, and grow the page above the target.
  test.beforeEach(async ({ page }) => {
    // With the page's smooth scrolling, as most visitors have it.
    await page.emulateMedia({ reducedMotion: 'no-preference' })
    await page.route(`${E2E_API_URL}/v1/demo/scenarios**`, async (route: Route) => {
      await new Promise((resolve) => setTimeout(resolve, 1200))
      await route.fallback()
    })
  })

  for (const id of ['demo', 'how-it-works', 'faq']) {
    test(`on a cold load of /#${id}`, async ({ page }) => {
      await page.goto(`/#${id}`)
      await expect.poll(() => sectionTop(page, id), { timeout: 15_000 }).toBe(MARGIN)
    })
  }

  test('when the chunk is slow to arrive', async ({ page }) => {
    await page.route(CHUNK, async (route: Route) => {
      await new Promise((resolve) => setTimeout(resolve, 1500))
      await route.fallback()
    })
    await page.goto('/#faq')
    await expect.poll(() => sectionTop(page, 'faq'), { timeout: 15_000 }).toBe(MARGIN)
  })

  test('from the header on another page', async ({ page }, info) => {
    test.skip(info.project.name.startsWith('phone'), 'The header links sit in the menu on phones.')
    await page.goto('/privacy')
    await page.getByRole('banner').getByRole('link', { name: 'How it works' }).click()
    await expect(page).toHaveURL(/\/#how-it-works$/)
    await expect.poll(() => sectionTop(page, 'how-it-works'), { timeout: 15_000 }).toBe(MARGIN)
  })
})

test.describe('history', () => {
  test('Back and Forward restore where the visitor was, not the fragment', async ({ page }) => {
    await page.goto('/#demo')
    await expect.poll(() => sectionTop(page, 'demo'), { timeout: 15_000 }).toBe(MARGIN)
    // The visitor reads on, past the demo, then leaves for another page.
    const saved = await page.evaluate(() => {
      window.scrollBy({ top: 1200, behavior: 'instant' })
      return Math.round(window.scrollY)
    })
    await page.waitForTimeout(300)
    // A click without scrolling to the link first, as Playwright's click would, so the position to restore stays put.
    await page.getByRole('contentinfo').getByRole('link', { name: 'Privacy' }).evaluate((link: HTMLElement) => {
      link.click()
    })
    await expect(page).toHaveURL(/\/privacy$/)

    await page.goBack()
    await expect(page).toHaveURL(/\/#demo$/)
    await expect.poll(() => restingScroll(page), { timeout: 15_000 }).toBe(saved)

    await page.goForward()
    await expect(page).toHaveURL(/\/privacy$/)
    await page.goBack()
    await expect.poll(() => restingScroll(page), { timeout: 15_000 }).toBe(saved)
  })

  test('a reload keeps a position that has no fragment', async ({ page }) => {
    await page.goto('/')
    await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
    const saved = await page.evaluate(() => {
      window.scrollTo({ top: 2500, behavior: 'instant' })
      return Math.round(window.scrollY)
    })
    await page.waitForTimeout(300)
    await page.reload()
    await expect.poll(() => restingScroll(page), { timeout: 15_000 }).toBe(saved)
  })
})

/*
 * A first visit to the landing page no longer shows the placeholder: the app waits for the sections' code and replaces the static
 * page in one step (e2e/swap.spec.ts). The placeholder is still what a visitor who arrives on another public page and then goes to
 * the landing page by a link meets, so these two tests start on /privacy and navigate to / with the sections' code held back.
 */
async function goHomeWithSectionsHeld(page: Page, target: 'home' | 'faq' = 'home'): Promise<{ release: () => void; requested: () => boolean }> {
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  let requested = false
  await page.route(CHUNK, async (route: Route) => {
    requested = true
    await held
    await route.fallback()
  })
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  if (target === 'home') {
    await page.getByRole('banner').getByRole('link', { name: 'PhishAI home' }).first().click()
  } else {
    // The header's link to the FAQ: in the bar on a wide screen, in the menu on a phone.
    const menuButton = page.getByRole('button', { name: 'Open menu' })
    if (await menuButton.isVisible()) {
      await menuButton.click()
      await page.getByRole('dialog', { name: 'Menu' }).getByRole('link', { name: 'FAQ' }).click()
    } else {
      await page.getByRole('banner').getByRole('link', { name: 'FAQ' }).click()
    }
    await expect(page).toHaveURL(/\/#faq$/)
  }
  await expect(page.getByRole('heading', { level: 1, name: HERO })).toBeVisible()
  return { release, requested: () => requested }
}

test('on the way to a section of the landing page from another page, scrolling while the sections are still on their way is not undone when they arrive', async ({ page }) => {
  // The address names a section (/#faq), so the sections' arrival would take the page there: that is what the visitor's own scrolling cancels.
  const { release } = await goHomeWithSectionsHeld(page, 'faq')
  await expect(page.locator('.below-the-fold-pending')).toBeAttached()
  // The visitor scrolls themselves while the chunk is pending, into the placeholder.
  await page.mouse.move(200, 300)
  await page.mouse.wheel(0, 1000)
  await page.waitForTimeout(300)
  const before = await page.evaluate(() => Math.round(window.scrollY))
  release()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible({ timeout: 15_000 })
  // Give the settle window (its quiet period) time to act, then check nothing moved the page back.
  await page.waitForTimeout(1500)
  const after = await page.evaluate(() => Math.round(window.scrollY))
  expect(before, `scrolled to ${String(before)}`).toBeGreaterThan(500)
  expect(Math.abs(after - before)).toBeLessThan(50)
  // And it is not where the address would have taken the page.
  const faqTop = await page.evaluate(() => Math.round(document.getElementById('faq')?.getBoundingClientRect().top ?? 0))
  expect(faqTop).toBeGreaterThan(300)
})

test('on the way to the landing page from another page, the placeholder holds the footer well down the page while the chunk is on its way', async ({ page }) => {
  const { release, requested } = await goHomeWithSectionsHeld(page)
  const placeholder = page.locator('.below-the-fold-pending')
  await expect(placeholder).toHaveAttribute('aria-busy', 'true')
  const footerTop = await page.getByRole('contentinfo').evaluate((footer) => footer.getBoundingClientRect().top / window.innerHeight)
  expect(footerTop).toBeGreaterThan(3)
  // Scrolling into the placeholder asks for the chunk (if the page had not already).
  await placeholder.scrollIntoViewIfNeeded()
  await expect.poll(requested).toBe(true)
  release()
  await expect(page.getByRole('region', { name: 'Phishing or legitimate?' })).toBeVisible()
  await expect(placeholder).toHaveCount(0)
})
