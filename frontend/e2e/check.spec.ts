// The free checker, the guides and the pages for firms, as a visitor uses them in the built site.
import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'
import { businessPages, interestForm } from '../src/features/business/content.ts'
import { checkPage } from '../src/features/check/content.ts'
import { PUBLIC_PAGES } from '../src/site/seo/pages.ts'
import { mockApi } from './support.ts'

const PASTED = 'https://www.paypal.com.secret-marker-4417.example/signin'

/** Everything the browser keeps for this origin, as one text. */
const stored = (page: Page) =>
  page.evaluate(async () => {
    const databases = 'databases' in indexedDB ? await indexedDB.databases() : []
    return JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage), document.cookie, databases, history.state, location.href])
  })

test('a check sends nothing, keeps nothing and works with the connection cut', async ({ page, context }) => {
  await mockApi(page)
  await page.goto('/check', { waitUntil: 'networkidle' })
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  const before = await stored(page)
  const requests: string[] = []
  page.on('request', (request) => requests.push(request.url()))
  await context.setOffline(true)
  await page.getByLabel(checkPage.field).fill(PASTED)
  await page.getByRole('button', { name: checkPage.submit }).click()
  const answer = page.locator('[data-outcome]')
  await expect(answer).toHaveAttribute('data-outcome', 'warning')
  await expect(answer.locator('mark')).toHaveText('secret-marker-4417.example')
  await expect(answer.getByRole('heading', { level: 2 })).toBeFocused()
  expect(requests).toEqual([])
  expect(await stored(page)).toBe(before)
  await expect(answer.locator('a[href*="secret-marker"]')).toHaveCount(0)
  // Letters of another alphabet are in a part of the font of their own: no file is asked for when they are pasted.
  await page.getByLabel(checkPage.field).fill('https://www.p\u0430yp\u0430l.example/\u0461\u1ea1\u017e')
  await page.keyboard.press('Enter')
  await expect(answer).toHaveAttribute('data-outcome', 'warning')
  await page.evaluate(() => document.fonts.ready)
  expect(requests).toEqual([])
  // Leaving and coming back finds an empty box: the address lived on the screen alone.
  await context.setOffline(false)
  await page.reload()
  await expect(page.getByLabel(checkPage.field)).toHaveValue('')
})

test('a pasted address is answered at once, and can be cleared', async ({ page }) => {
  await mockApi(page)
  await page.goto('/check')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  const field = page.getByLabel(checkPage.field)
  await field.focus()
  await field.evaluate((element) => {
    const data = new DataTransfer()
    data.setData('text/plain', 'PayPal Support <paypal.support@gmail.com>')
    element.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))
  })
  await expect(page.locator('[data-outcome]')).toBeVisible()
  await page.getByRole('button', { name: checkPage.clear }).click()
  await expect(page.locator('[data-outcome]')).toHaveCount(0)
  await expect(field).toBeFocused()
})

test('a message with one true link and one false one is answered about the false one', async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/check')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.getByLabel(checkPage.field).fill('Your account is limited. Help: https://www.paypal.com/help Restore it now at https://paypa1-secure.com/login')
  await page.getByRole('button', { name: checkPage.submit }).click()
  const answer = page.locator('[data-outcome]')
  await expect(answer).toHaveAttribute('data-outcome', 'warning')
  await expect(answer.locator('mark')).toHaveText('paypa1-secure.com')
  await expect(answer.locator('[data-other]')).toHaveAttribute('data-other', 'known')
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0)
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(violations.map((violation) => violation.id)).toEqual([])
})

for (const { path, kind } of PUBLIC_PAGES) {
  if (kind !== 'tool' && kind !== 'guides' && kind !== 'guide' && kind !== 'business') continue
  test(`${path} fits the screen and has no accessibility problem axe can find`, async ({ page }) => {
    await mockApi(page)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.goto(path)
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    if (path === '/check') {
      await page.getByLabel(checkPage.field).fill(PASTED)
      await page.keyboard.press('Enter')
      await expect(page.locator('[data-outcome]')).toBeVisible()
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0)
    const { violations } = await new AxeBuilder({ page }).analyze()
    expect(violations.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`)).toEqual([])
    // Nothing in an example can be followed: every link on the page is the site's own or a named source.
    const links = await page.locator('main a').evaluateAll((all) => all.map((link) => link.getAttribute('href') ?? ''))
    for (const href of links) expect(href).toMatch(/^(\/|#|mailto:admin@phishai\.co$|https:\/\/)/)
  })
}

test('the guides lead to each other and to practice', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const footer = page.getByRole('navigation', { name: 'Explore' })
  await footer.getByRole('link', { name: 'All guides' }).click()
  await expect(page).toHaveURL(/\/guides$/)
  await page.getByRole('main').getByRole('link', { name: /I clicked a phishing link/ }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('I clicked a phishing link. What do I do now?')
  await page.getByRole('navigation', { name: /breadcrumb/i }).getByRole('link', { name: 'Guides' }).click()
  await expect(page).toHaveURL(/\/guides$/)
})

test('a firm can ask about an offer, and gets a receipt', async ({ page }) => {
  await mockApi(page)
  const bodies: unknown[] = []
  await page.route('**/v1/waitlist', async (route) => {
    if (route.request().method() === 'POST') bodies.push(route.request().postDataJSON())
    await route.fulfill({ status: 202, json: { status: 'received' }, headers: { 'access-control-allow-origin': '*', 'access-control-allow-headers': '*' } })
  })
  await page.goto('/brand-watch')
  await page.getByLabel('Email').fill('dana@example.com')
  await page.getByRole('button', { name: businessPages['brand-watch'].submit }).click()
  await expect(page.getByRole('heading', { name: interestForm.successTitle })).toBeFocused()
  expect(bodies).toEqual([{ email: 'dana@example.com', interest: 'brand_watch', consentVersion: '2026-12-27' }])
})

/** What is moving in the page, off screen parts included. */
const moving = (page: Page) => page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === 'running').map((animation) => (animation instanceof CSSAnimation ? animation.animationName : 'transition')))

test('an answer is all there within a second, and its light is over by then', async ({ page }) => {
  await mockApi(page)
  await page.goto('/check')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  // The longest animation in the answer, read as it is drawn.
  await page.evaluate(() => {
    const seen = window as unknown as { __end?: number }
    new MutationObserver(() => {
      const ends = document.getAnimations().flatMap(({ effect }) => (effect instanceof KeyframeEffect && effect.target?.closest('[data-outcome]') ? [Number(effect.getComputedTiming().endTime)] : []))
      if (ends.length > 0) seen.__end ??= Math.max(...ends)
    }).observe(document.body, { childList: true, subtree: true })
  })
  await page.getByLabel(checkPage.field).fill('https://www.paypa1.example/')
  await page.getByRole('button', { name: checkPage.submit }).click()
  await expect(page.locator('[data-outcome] mark')).toHaveText('paypa1.example')
  const end = await page.evaluate(() => (window as unknown as { __end?: number }).__end)
  expect(end).toBeGreaterThan(0)
  expect(end).toBeLessThanOrEqual(1000)
})

test('the page below the checker’s form does not move when the app arrives', async ({ page }) => {
  await mockApi(page)
  await page.addInitScript(() => {
    const seen = window as unknown as { __shift: number }
    seen.__shift = 0
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) seen.__shift += (entry as PerformanceEntry & { value: number }).value
    }).observe({ type: 'layout-shift', buffered: true })
  })
  await page.goto('/check')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await expect(page.getByLabel(checkPage.field)).toBeVisible()
  await page.waitForTimeout(500)
  // Under the limit for a steady page. The web font taking the fallback's place moves the lead by a line on a phone (about 0.05); a form that was not there before moved everything (0.31).
  expect(await page.evaluate(() => (window as unknown as { __shift: number }).__shift)).toBeLessThan(0.1)
})

test('nothing moves on the checker, a guide or a page for firms under reduced motion', async ({ page }) => {
  await mockApi(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  for (const path of ['/check', '/guides/fake-payment-emails', '/brand-watch']) {
    await page.goto(path)
    await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
    await expect.poll(() => moving(page), path).toEqual([])
  }
})

test('the footer’s control stops the light on the checker, and an answer then stands still', async ({ page }) => {
  await mockApi(page)
  await page.goto('/check')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await page.getByRole('contentinfo').getByRole('button', { name: 'Pause animations' }).click()
  await page.evaluate(() => { window.scrollTo({ top: 0, behavior: 'instant' }) })
  await page.getByLabel(checkPage.field).fill('https://www.chase.com/')
  await page.getByRole('button', { name: checkPage.submit }).click()
  await expect(page.locator('[data-outcome]')).toHaveAttribute('data-outcome', 'known')
  await expect.poll(async () => (await moving(page)).filter((name) => name.startsWith('scan-'))).toEqual([])
})

test('the guide for somebody who has just clicked has nothing that moves', async ({ page }) => {
  await mockApi(page)
  await page.goto('/guides/clicked-a-phishing-link')
  await expect(page.locator('html')).toHaveAttribute('data-app-ready', '')
  await expect.poll(() => moving(page)).toEqual([])
})
