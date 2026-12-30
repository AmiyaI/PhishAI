// Continue with Google and Apple, in the build that has them (and teams): the whole round trip
// through the real Amplify code, with the Cognito domain mocked (e2e/cognitoDomain.ts). No deployed
// environment is built this way yet; e2e/social-off.spec.ts holds the deployed build to having none
// of it, and e2e/social-signup-closed.spec.ts has the build in waitlist mode.
import { expect, test, type Page } from '@playwright/test'
import { INVITATION_TOKEN } from '../src/test/team.ts'
import { FakeTeam } from '../src/test/teamApi.ts'
import { GOOGLE_USER, REFUSED, mockCognitoDomain, storedSessions, type DomainAnswer } from './cognitoDomain.ts'
import { E2E_COGNITO, E2E_OAUTH_DOMAIN } from './env.ts'
import { enforcePolicy, testPolicy, violations } from './policy.ts'
import { callerOf, expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'
import { NOW } from './team.ts'

const CALLBACK = '/app/auth/callback'
const continueWithGoogle = (page: Page) => page.getByRole('button', { name: 'Continue with Google' }).click()
/** The API with teams, which this build has: Home asks for the person's team whenever its card has loaded, in every test that gets there. */
const mockSite = (page: Page) => mockApi(page, { team: new FakeTeam({ me: null }) })
const home = (page: Page) => page.getByRole('heading', { level: 1, name: /^Level \d+ · / })

test('Continue with Google signs in, returns to the page the person wanted, and the API gets its token', async ({ page, baseURL }) => {
  await mockSite(page)
  const callers = new Set<string | null>()
  page.on('request', (request) => {
    if (request.headers().authorization) callers.add(callerOf({ request: () => request } as Parameters<typeof callerOf>[0]))
  })
  const cognito = await mockCognitoDomain(page)

  await page.goto('/app/progress')
  await expect(page).toHaveURL(/\/sign-in$/)
  await continueWithGoogle(page)

  // Back on the page the person asked for, not the default.
  await expect(page).toHaveURL(/\/app\/progress$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
  const [asked] = cognito.authorize
  expect(cognito.authorize).toHaveLength(1)
  expect(Object.fromEntries(asked?.searchParams ?? [])).toMatchObject({
    identity_provider: 'Google',
    response_type: 'code',
    scope: 'openid email aws.cognito.signin.user.admin',
    redirect_uri: `${String(baseURL)}${CALLBACK}`,
    code_challenge_method: 'S256',
  })
  // Where the person was going is this tab's business: Cognito and Google are not told. `state` is Amplify's random value
  // alone, which would carry anything of ours after a hyphen.
  expect(asked?.href).not.toContain('progress')
  expect(asked?.searchParams.get('state')).toMatch(/^[A-Za-z0-9]{32}$/)
  // The code is exchanged with the PKCE verifier Amplify kept.
  const [body] = cognito.tokenBodies
  expect(body?.get('grant_type')).toBe('authorization_code')
  expect(body?.get('code')).toBe('e2e-code')
  expect(body?.get('code_verifier')).toMatch(/^[\w-]{43,128}$/)
  await expect.poll(() => [...callers]).toEqual([GOOGLE_USER.sub])
  // Nothing of the round trip is left behind for the next sign-in.
  expect(await page.evaluate(() => window.sessionStorage.getItem('phishai-sign-in-return'))).toBeNull()
})

test('Continue with Apple from sign up offers Apple to Cognito and opens the app', async ({ page }) => {
  await mockSite(page)
  const cognito = await mockCognitoDomain(page)
  await page.goto('/sign-up')
  await page.getByRole('button', { name: 'Continue with Apple' }).click()
  await expect(page).toHaveURL(/\/app$/)
  await expect(home(page)).toBeVisible()
  expect(cognito.authorize.map((url) => url.searchParams.get('identity_provider'))).toEqual(['SignInWithApple'])
})

for (const [name, answer, heading] of [
  ['a cancelled sign-in', { error: 'access_denied' }, 'Sign in was cancelled'],
  ['a provider error', { error: 'server_error', description: 'Google Error - 400 invalid_client' }, 'Sign in did not finish'],
  ['an email that already has a password account', { error: 'invalid_request', description: REFUSED.passwordAccount }, 'Sign in with your password'],
  ['an address the provider did not confirm', { error: 'invalid_request', description: REFUSED.notVerified }, 'We need a checked email address'],
] as const) {
  test(`${name} is explained plainly and signs nobody in`, async ({ page, baseURL }) => {
    await mockSite(page)
    await mockCognitoDomain(page, () => answer)
    await page.goto('/sign-in')
    await continueWithGoogle(page)
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    await expect(page.getByRole('main').getByRole('link', { name: 'Sign in with email' })).toBeVisible()
    // Cognito's words are gone from the address, so they are in no history, copied link or screenshot.
    await expect(page).toHaveURL(`${String(baseURL)}${CALLBACK}`)
    expect(await storedSessions(page)).toEqual([])
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
}

test('the first sign-in that links a password account asks once more, then signs in to that account', async ({ page }) => {
  await mockSite(page)
  const cognito = await mockCognitoDomain(page, (attempt) => (attempt === 1 ? { error: 'invalid_request', description: REFUSED.linked } : { code: 'e2e-code' }))
  await page.goto('/sign-in')
  await continueWithGoogle(page)
  await expect(page.getByRole('heading', { level: 1, name: 'One more step' })).toBeVisible()
  await expect(page.getByText('Your progress stays on your existing account.')).toBeVisible()
  await expectAccessible(page)

  await continueWithGoogle(page)
  await expect(page).toHaveURL(/\/app$/)
  expect(cognito.authorize).toHaveLength(2)
})

test('a callback nobody here started signs nobody in: another person’s code cannot be slipped into this browser', async ({ page }) => {
  await mockSite(page)
  const cognito = await mockCognitoDomain(page)
  await page.goto(`${CALLBACK}?code=somebody-elses&state=${'a'.repeat(32)}`)
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeVisible({ timeout: 15_000 })
  expect(cognito.tokenBodies).toEqual([])
  expect(await storedSessions(page)).toEqual([])
})

test('signing out of a Google sign-in also ends the Cognito session and returns home', async ({ page, baseURL }, testInfo) => {
  await mockSite(page)
  const cognito = await mockCognitoDomain(page)
  await page.goto('/sign-in')
  await continueWithGoogle(page)
  await expect(home(page)).toBeVisible()

  if (testInfo.project.name.startsWith('phone')) {
    await page.getByRole('button', { name: 'Open menu' }).click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(`${String(baseURL)}/`)
  expect(cognito.logouts.map((url) => [url.searchParams.get('client_id'), url.searchParams.get('logout_uri')])).toEqual([[E2E_COGNITO.clientId, `${String(baseURL)}/`]])
  expect(await storedSessions(page)).toEqual([])
})

test('the pages with the provider buttons, and the words the legal pages gain, are accessible and fit the screen', async ({ page }) => {
  await mockSite(page)
  for (const path of ['/sign-in', '/sign-up']) {
    await page.goto(path)
    await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Continue with Apple' })).toBeVisible()
    await expect(page.getByText(/this creates your account and you agree to the/)).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  }
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { level: 2, name: 'Continue with Google or Apple' })).toBeVisible()
  await expectAccessible(page)
  await page.goto('/terms')
  await expect(page.getByText(/^If you sign in with Google or Apple, keep/)).toBeVisible()
})

test.describe('an invitation to a team', () => {
  const linked = (attempt: number): DomainAnswer => (attempt === 1 ? { error: 'invalid_request', description: REFUSED.linked } : { code: 'e2e-code' })

  /** Opens the invitation signed out and goes to make an account; `leaks` are the requests that name the secret anywhere outside a body to the API. */
  async function invited(page: Page, answer?: (attempt: number) => DomainAnswer) {
    const leaks: string[] = []
    page.on('request', (request) => {
      const outside = new URL(request.url()).host === E2E_OAUTH_DOMAIN ? (request.postData() ?? '') : ''
      if ([request.url(), outside, ...Object.values(request.headers())].some((text) => text.includes(INVITATION_TOKEN))) leaks.push(request.url())
    })
    page.on('console', (message) => {
      if (message.text().includes(INVITATION_TOKEN)) leaks.push(`console: ${message.text()}`)
    })
    await page.clock.setFixedTime(NOW)
    await mockSite(page)
    const cognito = await mockCognitoDomain(page, answer, NOW.getTime())
    await page.goto(`/app/join#${INVITATION_TOKEN}`)
    await expect(page).toHaveURL(/\/sign-in$/)
    return { cognito, leaks }
  }

  async function expectInvitation(page: Page, { cognito, leaks }: Awaited<ReturnType<typeof invited>>) {
    await expect(page.getByRole('heading', { level: 1, name: 'Join Harbor Dental' })).toBeVisible()
    await expect(page).toHaveURL(/\/app\/join$/)
    // Neither the secret nor the page it belongs to went to Cognito, and with it to Google.
    for (const url of cognito.authorize) {
      expect(url.href).not.toContain('join')
      expect(url.searchParams.get('state')).toMatch(/^[A-Za-z0-9]{32}$/)
    }
    expect(leaks).toEqual([])
  }

  test('is where a new person lands who signs up with Google, and they can join', async ({ page }) => {
    const seen = await invited(page)
    await page.getByRole('main').getByRole('link', { name: 'Create an account' }).click()
    await expect(page).toHaveURL(/\/sign-up$/)
    await continueWithGoogle(page)
    await expectInvitation(page, seen)
    await page.getByLabel('Your name').fill('Noor')
    await page.keyboard.press('Enter')
    await expect(page.getByText('You are in Harbor Dental.')).toBeFocused()
    expect(seen.leaks).toEqual([])
  })

  test('is where a person lands who already had a Google account here', async ({ page }) => {
    const seen = await invited(page)
    await continueWithGoogle(page)
    await expectInvitation(page, seen)
  })

  for (const [name, first] of [
    ['a cancelled sign-in', { error: 'access_denied' }],
    ['an error', { error: 'server_error', description: 'Google Error - 500' }],
  ] as const) {
    test(`is still there after ${name}, whichever way the person goes on`, async ({ page }) => {
      const seen = await invited(page, (attempt) => (attempt === 1 ? first : { code: 'e2e-code' }))
      await page.getByRole('main').getByRole('link', { name: 'Create an account' }).click()
      await continueWithGoogle(page)
      const again = page.getByRole('main').getByRole('link', { name: 'Sign in with email' })
      await expect(again).toBeVisible()
      // By email: the sign in page still knows the invitation. Back, and by Google again.
      await again.click()
      await expect(page.getByText(/invited to a team/)).toBeVisible()
      await continueWithGoogle(page)
      await expectInvitation(page, seen)
    })
  }

  test('is where the second continue leads after an account was linked', async ({ page }) => {
    const seen = await invited(page, linked)
    await page.getByRole('main').getByRole('link', { name: 'Create an account' }).click()
    await continueWithGoogle(page)
    await expect(page.getByRole('heading', { level: 1, name: 'One more step' })).toBeVisible()
    await continueWithGoogle(page)
    await expectInvitation(page, seen)
    expect(seen.cognito.authorize).toHaveLength(2)
  })
})

/** The deployed policy as infra/hosting/render-custom-http.sh renders it with a provider on: the Cognito domain in connect-src, nothing else. */
const POLICY_WITH_DOMAIN = testPolicy([`https://${E2E_OAUTH_DOMAIN}`])

test('the whole Google round trip runs under the rendered policy, which needs only the Cognito domain in connect-src', async ({ page, baseURL }) => {
  await mockSite(page)
  await mockCognitoDomain(page)
  await enforcePolicy(page, String(baseURL), POLICY_WITH_DOMAIN)
  await page.goto('/sign-in')
  await continueWithGoogle(page)
  await expect(home(page)).toBeVisible()
  expect(await violations(page)).toEqual([])
})

test('without the Cognito domain in connect-src the code exchange is blocked, so nobody is signed in', async ({ page, baseURL }) => {
  await mockSite(page)
  await mockCognitoDomain(page)
  await enforcePolicy(page, String(baseURL))
  await page.goto('/sign-in')
  await continueWithGoogle(page)
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeVisible({ timeout: 15_000 })
  expect((await violations(page)).map(({ directive, blocked }) => `${directive} ${blocked}`)).toContain(`connect-src https://${E2E_OAUTH_DOMAIN}/oauth2/token`)
})
