// The site as it is deployed, without Google or Apple sign-in (VITE_SOCIAL_SIGN_IN not set): no
// button, page or word of them, and none of their code or styles in what is published.
// e2e/social-sign-in.spec.ts has the build with them.
import { expect, test } from '@playwright/test'
import { readFileSync, readdirSync } from 'node:fs'
import { mockApi } from './support.ts'

test('a build without Google and Apple holds none of their pages, words or code', () => {
  const assets = new URL('../.e2e/accounts/assets/', import.meta.url)
  const socialAssets = new URL('../.e2e/social/assets/', import.meta.url)
  const holding = (folder: URL, words: string) => readdirSync(folder).filter((name) => !name.endsWith('.map') && readFileSync(new URL(name, folder), 'utf8').includes(words))
  // Words of the callback page and the privacy page, the key of the page to return to, the scope only the redirect asks for
  // the Cognito domain and the button's class (in two parts: Tailwind reads this file too). The build with them proves the
  // search finds each. Google's logo is a file there and here is not one.
  for (const words of ['Sign in was cancelled', 'or use your email', 'has checked that it is yours', 'phishai-sign-in-return', 'aws.cognito.signin.user.admin', 'phishai-e2e-signin', ['btn', 'google'].join('-')]) {
    expect(holding(assets, words), words).toEqual([])
    expect(holding(socialAssets, words).length, words).toBeGreaterThan(0)
  }
  const logos = (folder: URL) => readdirSync(folder).filter((name) => name.startsWith('google-g'))
  expect([logos(assets).length, logos(socialAssets).length]).toEqual([0, 1])
})

test('there is no button, callback page or word of a provider', async ({ page }) => {
  await mockApi(page)
  for (const path of ['/sign-in', '/sign-up']) {
    await page.goto(path)
    await expect(page.getByLabel('Password')).toBeVisible()
    await expect(page.getByRole('button', { name: /Continue with/ })).toHaveCount(0)
    await expect(page.getByText(/Google|Apple|or use your email/)).toHaveCount(0)
  }
  for (const [path, name] of [['/privacy', 'Privacy'], ['/terms', 'Terms']] as const) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
    await expect(page.getByText(/Google|sign in with Apple/)).toHaveCount(0)
  }
  await page.goto('/app/auth/callback?code=abc&state=def')
  await expect(page.getByRole('heading', { level: 1, name: 'This link leads nowhere' })).toBeVisible()
})
