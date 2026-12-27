// The build without sign in configured (no Cognito): what search engines are told about it.
// Its sign up page renders "Sign in is not available", so it must not be listed, canonical or
// titled as a sign up page. The other variants are checked in e2e/seo.spec.ts and
// e2e/waitlist-seo.spec.ts; the rules in scripts/seo.test.ts.
import { expect, test } from '@playwright/test'
import { indexablePages } from '../src/site/seo/pages.ts'
import { liveApp } from './support.ts'

test('the sitemap lists no account page', async ({ request, baseURL }) => {
  const urls = [...(await (await request.get(`${baseURL}/sitemap.xml`)).text()).matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1])
  expect(urls).toEqual(indexablePages({ production: true, signupMode: 'open', accounts: false }).map((page) => `${baseURL}${page.path}`))
  for (const path of ['/sign-up', '/waitlist', '/sign-in', '/confirm', '/forgot-password']) expect(urls).not.toContain(`${baseURL}${path}`)
  for (const path of ['/', '/check', '/guides', '/teams', '/privacy', '/terms']) expect(urls).toContain(`${baseURL}${path}`)
})

for (const path of ['/sign-up', '/sign-in', '/confirm', '/forgot-password']) {
  test(`${path} is noindex, has no canonical, and its title says what it shows`, async ({ request, page, baseURL }) => {
    const html = await (await request.get(`${baseURL}${path}`)).text()
    expect(html).toContain('<meta name="robots" content="noindex, nofollow" />')
    expect(html).not.toContain('rel="canonical"')
    expect(html).toContain('<title>Sign in is not available · PhishAI</title>')
    liveApp(page)
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('Sign in is not available')
    await expect(page).toHaveTitle('Sign in is not available · PhishAI')
    await expect(page.locator('meta[name="robots"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
  })
}
