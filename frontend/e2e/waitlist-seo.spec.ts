// The build in waitlist mode: the waitlist page is the one to list and the sign up page is a
// redirect to it, so its head must not offer a second indexable sign up page.
import { expect, test } from '@playwright/test'
import { waitlistEntry } from '../src/features/waitlist/content.ts'
import { indexablePages } from '../src/site/seo/pages.ts'
import { liveApp } from './support.ts'

test('the sitemap lists the waitlist page and not the sign up page', async ({ request, baseURL }) => {
  const urls = [...(await (await request.get(`${baseURL}/sitemap.xml`)).text()).matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1])
  expect(urls).toEqual(indexablePages({ production: true, signupMode: 'waitlist', accounts: true }).map((page) => `${baseURL}${page.path}`))
  for (const path of ['/sign-up', '/sign-in', '/confirm', '/forgot-password']) expect(urls).not.toContain(`${baseURL}${path}`)
  for (const path of ['/', '/check', '/guides', '/teams', '/waitlist', '/privacy', '/terms']) expect(urls).toContain(`${baseURL}${path}`)
})

test('the waitlist page is canonical and titled for what it shows', async ({ request, page, baseURL }) => {
  const html = await (await request.get(`${baseURL}/waitlist`)).text()
  expect(html).toContain(`<link rel="canonical" href="${baseURL}/waitlist" />`)
  expect(html).not.toContain('noindex')
  liveApp(page)
  await page.goto('/waitlist')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Join the waitlist')
  await expect(page).toHaveTitle('Join the waitlist · PhishAI')
})

test('the sign up address is noindex with no canonical, and ends on the waitlist with no stale tag', async ({ request, page, baseURL }) => {
  const html = await (await request.get(`${baseURL}/sign-up`)).text()
  expect(html).toContain('noindex, nofollow')
  expect(html).not.toContain('rel="canonical"')
  liveApp(page)
  await page.goto('/sign-up')
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Join the waitlist')
  await expect(page.locator('meta[name="robots"]')).toHaveCount(0)
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', /\/waitlist$/)
})

test('the waitlist build says nothing about creating an account being free, in the page or in the structured data', async ({ request, baseURL }) => {
  const html = await (await request.get(`${baseURL}/`)).text()
  const answer = waitlistEntry.faqAnswers['Is PhishAI free?'] ?? ''
  expect(answer).not.toBe('')
  expect(html).not.toContain('creating an account costs nothing')
  // The visible answer and the FAQPage markup carry the same, true, words.
  expect(html.split(answer.replace(/'/g, '&#x27;')).length - 1).toBeGreaterThanOrEqual(2)
})
