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
