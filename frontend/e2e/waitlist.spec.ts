// Runs against the build in waitlist mode (VITE_SIGNUP_MODE=waitlist), in both themes at
// 390 and 1280 pixels (playwright.config.ts). WAITLIST_SHOTS=<directory> also saves review
// screenshots of the form's states there.
import { expect, test, type Page, type Route } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { CONTACT_EMAIL } from '../src/site/contact.ts'
import { DANA, expectAccessible, expectNoHorizontalOverflow, json, mockApi, problem, quotaExceeded, signIn } from './support.ts'

const SHOTS = process.env.WAITLIST_SHOTS

async function shot(page: Page, name: string) {
  if (!SHOTS) return
  const directory = join(SHOTS, test.info().project.name.replace(/-waitlist$/, ''))
  mkdirSync(directory, { recursive: true })
  await page.screenshot({ path: join(directory, `${name}.png`), fullPage: true })
}

async function fill(page: Page, address = 'dana@example.com') {
  await page.getByLabel('Email').fill(address)
  await page.getByRole('button', { name: 'Join the waitlist' }).click()
}

test('the sign up route leads to the waitlist form, which passes axe', async ({ page }) => {
  await mockApi(page)
  await page.goto('/sign-up')
  await expect(page).toHaveURL(/\/waitlist$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeVisible()
  await expect(page.getByLabel('Password')).toHaveCount(0)
  await expect(page.getByText(/keeps your email address only to tell you when accounts open/)).toBeVisible()
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await shot(page, 'form')
})

test('joining sends the address with no token and confirms', async ({ page }) => {
  const requests: { body: unknown; authorization: string | undefined }[] = []
  await mockApi(page, {
    waitlist: async (route: Route) => {
      requests.push({ body: route.request().postDataJSON(), authorization: route.request().headers().authorization })
      await json(route, { status: 'received' }, 202)
    },
  })
  await page.goto('/waitlist?utm_medium=cpc&utm_campaign=launch')
  await fill(page)
  const done = page.getByRole('heading', { name: 'You are on the waitlist' })
  await expect(done).toBeVisible()
  await expect(done).toBeFocused()
  expect(requests).toEqual([{ body: { email: 'dana@example.com', consentVersion: '2026-11-25', source: 'ads' }, authorization: undefined }])
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await shot(page, 'success')
})

test('the form works from the keyboard alone', async ({ page }) => {
  await mockApi(page)
  await page.goto('/waitlist')
  await page.getByLabel('Email').focus()
  await page.keyboard.type('dana@example.com')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'You are on the waitlist' })).toBeFocused()
})

test('the hidden field is out of reach of the keyboard', async ({ page }) => {
  await mockApi(page)
  await page.goto('/waitlist')
  await page.getByLabel('Email').focus()
  // From the address, Tab reaches the removal address, the privacy link and then the button,
  // never the hidden field.
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: CONTACT_EMAIL })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'privacy page' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Join the waitlist' })).toBeFocused()
})

test('an address the browser cannot accept is caught before sending', async ({ page }) => {
  let sent = 0
  await mockApi(page, {
    waitlist: async (route: Route) => {
      sent += 1
      await json(route, { status: 'received' }, 202)
    },
  })
  await page.goto('/waitlist')
  await fill(page, 'not-an-address')
  await expect(page.getByText('Enter an email address like name@example.com.')).toBeVisible()
  await expect(page.getByLabel('Email')).toBeFocused()
  expect(sent).toBe(0)
  await shot(page, 'invalid')
})

test('a rate limited request says why and keeps the address', async ({ page }) => {
  await mockApi(page, { waitlist: (route: Route) => quotaExceeded(route, 'req-e2e', { kind: 'waitlist', scope: 'user' }) })
  await page.goto('/waitlist')
  await fill(page)
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('Too many sign ups came from your network today')
  await expect(alert).toContainText('It resets')
  await expect(page.getByLabel('Email')).toHaveValue('dana@example.com')
  await expectAccessible(page)
  await expectNoHorizontalOverflow(page)
  await shot(page, 'rate-limited')
})

test('a full list says nothing was saved', async ({ page }) => {
  await mockApi(page, { waitlist: (route: Route) => problem(route, 409, 'waitlist_full') })
  await page.goto('/waitlist')
  await fill(page)
  await expect(page.getByRole('alert')).toContainText('The waitlist is full right now, so your address was not saved.')
  await shot(page, 'full')
})

test('the busy state shows while the request runs', async ({ page }) => {
  let release: () => void = () => undefined
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await mockApi(page, {
    waitlist: async (route: Route) => {
      await held
      await json(route, { status: 'received' }, 202)
    },
  })
  await page.goto('/waitlist')
  await fill(page)
  const busy = page.getByRole('button', { name: 'Joining' })
  await expect(busy).toBeDisabled()
  await shot(page, 'loading')
  release()
  await expect(page.getByRole('heading', { name: 'You are on the waitlist' })).toBeVisible()
})

test('sign in leads new visitors to the waitlist and still takes existing accounts', async ({ page }) => {
  await mockApi(page)
  await page.goto('/sign-in')
  await expect(page.getByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
  await expect(page.getByRole('link', { name: 'Create an account' })).toHaveCount(0)
  await expectAccessible(page)
})

test('an existing account signs in and trains as before', async ({ page }) => {
  await mockApi(page)
  await signIn(page, DANA)
  await page.goto('/app/train')
  await expect(page).toHaveURL(/\/app\/train$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Train' })).toBeVisible()
  await page.goto('/waitlist')
  await expect(page).toHaveURL(/\/app\/train$/)
})

test('the demo works and its end leads to the waitlist', async ({ page }) => {
  await mockApi(page)
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  for (let index = 0; index < 5; index += 1) {
    await demo.getByRole('button', { name: 'Phishing' }).click()
    await demo.getByRole('button', { name: index === 4 ? 'See your score' : 'Next scenario' }).click()
  }
  await expect(demo.getByRole('heading', { name: /^You spotted/ })).toBeVisible()
  await expect(demo.getByRole('link', { name: 'Join the waitlist' })).toHaveAttribute('href', '/waitlist')
})

test('the landing page says accounts are not open yet and links the waitlist', async ({ page }) => {
  await mockApi(page)
  await page.goto('/')
  const cta = page.getByRole('region', { name: 'Ready to test your instincts?' })
  await cta.scrollIntoViewIfNeeded()
  await expect(cta.getByText('Accounts are not open yet.')).toBeVisible()
  await cta.getByRole('link', { name: 'Join the waitlist' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Join the waitlist' })).toBeVisible()
})
