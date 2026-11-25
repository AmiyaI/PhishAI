// Continue with Google and Apple, through the real Amplify code in the built site, with
// the Cognito domain mocked at the network boundary: its authorize endpoint answers with
// the redirect Cognito would send after the provider (a code, or an error), its token
// endpoint with tokens, and its logout endpoint with the redirect home. Nothing reaches
// AWS, Google or Apple.
import { expect, test, type Page, type Route } from '@playwright/test'
import { parseCsp, readSiteHeaders, serializeCsp, siteAppRoot } from '../scripts/hosting.ts'
import { E2E_API_URL, E2E_AUDIO_ORIGIN, E2E_COGNITO, E2E_OAUTH_DOMAIN } from './env.ts'
import { callerOf, expectAccessible, expectNoHorizontalOverflow, generatedScenario, json, mockApi } from './support.ts'

const GOOGLE_USER = { sub: 'e2e-google-sub', username: 'Google_110169484474386276334', email: 'dana@gmail.com' }

function base64Url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString('base64url')
}

function fakeJwt(payload: object): string {
  return `${base64Url({ alg: 'none', typ: 'JWT' })}.${base64Url(payload)}.signature`
}

/** The tokens Cognito's token endpoint returns for a federated sign-in: the access token carries the authorizer's scope. */
function tokens() {
  const now = Math.floor(Date.now() / 1000)
  const claims = { sub: GOOGLE_USER.sub, iat: now, exp: now + 3600, iss: `https://cognito-idp.${E2E_COGNITO.region}.amazonaws.com/${E2E_COGNITO.userPoolId}` }
  return {
    access_token: fakeJwt({
      ...claims,
      token_use: 'access',
      client_id: E2E_COGNITO.clientId,
      username: GOOGLE_USER.username,
      scope: 'openid email aws.cognito.signin.user.admin',
    }),
    id_token: fakeJwt({ ...claims, token_use: 'id', aud: E2E_COGNITO.clientId, email: GOOGLE_USER.email, 'cognito:username': GOOGLE_USER.username }),
    refresh_token: 'e2e-refresh-token',
    token_type: 'Bearer',
    expires_in: 3600,
  }
}

type Authorize = { provider: string | null; scope: string | null; redirectUri: string | null; challengeMethod: string | null }
type CognitoAnswer = { code: string } | { error: string; description?: string }

/**
 * Mocks the Cognito domain. `answer` decides what each authorize request comes back
 * with; every authorize request and token request is recorded.
 */
async function mockCognitoDomain(page: Page, answer: (attempt: number) => CognitoAnswer) {
  const authorize: Authorize[] = []
  const tokenBodies: URLSearchParams[] = []
  const logouts: URL[] = []
  await page.route(`https://${E2E_OAUTH_DOMAIN}/**`, async (route: Route) => {
    const url = new URL(route.request().url())
    if (url.pathname === '/oauth2/authorize') {
      authorize.push({
        provider: url.searchParams.get('identity_provider'),
        scope: url.searchParams.get('scope'),
        redirectUri: url.searchParams.get('redirect_uri'),
        challengeMethod: url.searchParams.get('code_challenge_method'),
      })
      const back = new URL(url.searchParams.get('redirect_uri') ?? '')
      const reply = answer(authorize.length)
      if ('code' in reply) back.searchParams.set('code', reply.code)
      else {
        back.searchParams.set('error', reply.error)
        if (reply.description) back.searchParams.set('error_description', reply.description)
      }
      back.searchParams.set('state', url.searchParams.get('state') ?? '')
      // A page that moves on to the callback (as Cognito's redirect does), so the callback
      // is a request of its own and gets the site's headers, Content-Security-Policy included.
      const target = back.toString().replaceAll('&', '&amp;').replaceAll('"', '&quot;')
      return route.fulfill({ status: 200, contentType: 'text/html', body: `<meta http-equiv="refresh" content="0;url=${target}">` })
    }
    if (url.pathname === '/oauth2/token') {
      tokenBodies.push(new URLSearchParams(route.request().postData() ?? ''))
      return json(route, tokens())
    }
    if (url.pathname === '/logout') {
      logouts.push(url)
      return route.fulfill({ status: 302, headers: { location: url.searchParams.get('logout_uri') ?? '/' } })
    }
    return route.fulfill({ status: 404 })
  })
  return { authorize, tokenBodies, logouts }
}

test('Continue with Google signs in, returns to the page the person wanted, and the API accepts its token', async ({ page, baseURL }) => {
  const callers: (string | null)[] = []
  await mockApi(page, {
    generate: async (route) => {
      callers.push(callerOf(route))
      await json(route, generatedScenario, 201)
    },
  })
  const cognito = await mockCognitoDomain(page, () => ({ code: 'e2e-code' }))

  await page.goto('/app/progress')
  await expect(page).toHaveURL(/\/sign-in$/)
  await page.getByRole('button', { name: 'Continue with Google' }).click()

  // Back on the page the person asked for, not the default.
  await expect(page).toHaveURL(/\/app\/progress$/)
  await expect(page.getByRole('heading', { level: 1, name: 'Progress' })).toBeVisible()
  expect(cognito.authorize).toEqual([
    { provider: 'Google', scope: 'openid email aws.cognito.signin.user.admin', redirectUri: `${baseURL}/auth/callback`, challengeMethod: 'S256' },
  ])
  // The code is exchanged with the PKCE verifier Amplify kept.
  const [body] = cognito.tokenBodies
  expect(body?.get('grant_type')).toBe('authorization_code')
  expect(body?.get('code')).toBe('e2e-code')
  expect(body?.get('code_verifier')).toMatch(/^[\w-]{43,128}$/)

  // A practice round starts with the federated account's own token.
  await page.goto('/app/train')
  await page.getByRole('button', { name: 'Generate scenario' }).click()
  await expect(page.getByRole('article', { name: /^Email:/ })).toBeVisible()
  expect(callers).toEqual([GOOGLE_USER.sub])
})

test('Continue with Apple from sign up offers Apple to Cognito and returns to the app', async ({ page }) => {
  await mockApi(page)
  const cognito = await mockCognitoDomain(page, () => ({ code: 'e2e-code' }))
  await page.goto('/sign-up')
  await page.getByRole('button', { name: 'Continue with Apple' }).click()
  await expect(page).toHaveURL(/\/app\/train$/)
  expect(cognito.authorize.map((a) => a.provider)).toEqual(['SignInWithApple'])
})

for (const [name, answer, heading] of [
  ['a cancelled sign-in', { error: 'access_denied' }, 'Sign in was cancelled'],
  ['a provider error', { error: 'server_error', description: 'Google Error - 400 invalid_client' }, 'Sign in did not finish'],
  [
    'an email that already has a password account',
    { error: 'invalid_request', description: 'PreSignUp failed with error PHISHAI_PASSWORD_ACCOUNT_EXISTS: This email already has a PhishAI account that signs in with a password.' },
    'Sign in with your password',
  ],
] as const) {
  test(`${name} is explained plainly and signs nobody in`, async ({ page }) => {
    await mockApi(page)
    await mockCognitoDomain(page, () => answer)
    await page.goto('/sign-in')
    await page.getByRole('button', { name: 'Continue with Google' }).click()
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeVisible()
    await expect(page.getByRole('main').getByRole('link', { name: 'Sign in with email' })).toBeVisible()
    expect(await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.accessToken')))).toEqual([])
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  })
}

test('the first sign-in that links a password account asks once more, then signs in to that account', async ({ page }) => {
  await mockApi(page)
  const cognito = await mockCognitoDomain(page, (attempt) =>
    attempt === 1 ? { error: 'invalid_request', description: `Already found an entry for username ${GOOGLE_USER.username}` } : { code: 'e2e-code' },
  )
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'One more step' })).toBeVisible()
  await expect(page.getByText('Your progress stays on your existing account.')).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page).toHaveURL(/\/app\/train$/)
  expect(cognito.authorize).toHaveLength(2)
})

test('signing out of a Google sign-in also ends the Cognito session and returns home', async ({ page, baseURL }, testInfo) => {
  await mockApi(page)
  const cognito = await mockCognitoDomain(page, () => ({ code: 'e2e-code' }))
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page).toHaveURL(/\/app\/train$/)

  if (testInfo.project.name.startsWith('phone')) {
    await page.getByRole('button', { name: 'Open menu' }).click()
    await page.getByRole('dialog', { name: 'Menu' }).getByRole('button', { name: 'Sign out' }).click()
  } else {
    await page.getByRole('navigation', { name: 'App' }).getByRole('button', { name: 'Sign out' }).click()
  }
  await expect(page).toHaveURL(`${baseURL}/`)
  expect(cognito.logouts.map((url) => [url.searchParams.get('client_id'), url.searchParams.get('logout_uri')])).toEqual([
    [E2E_COGNITO.clientId, `${baseURL}/`],
  ])
  expect(await page.evaluate(() => Object.keys(window.localStorage).filter((key) => key.endsWith('.accessToken')))).toEqual([])
})

test('the sign in pages with the provider buttons are accessible and fit the screen', async ({ page }) => {
  await mockApi(page)
  for (const path of ['/sign-in', '/sign-up']) {
    await page.goto(path)
    await expect(page.getByRole('button', { name: 'Continue with Google' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Continue with Apple' })).toBeVisible()
    await expectAccessible(page)
    await expectNoHorizontalOverflow(page)
  }
})

/**
 * The deployed policy as infra/hosting/render-custom-http.sh renders it with social sign-in
 * on (the Cognito domain added to connect-src, nothing else), plus the e2e API and audio
 * hosts; upgrade-insecure-requests is dropped for vite preview's plain http.
 */
function policy({ withCognitoDomain }: { withCognitoDomain: boolean }): string {
  const deployed = readSiteHeaders(siteAppRoot()).get('content-security-policy')
  if (!deployed) throw new Error('customHttp.yml has no Content-Security-Policy.')
  const csp = parseCsp(deployed)
  const extra = withCognitoDomain ? [`https://${E2E_OAUTH_DOMAIN}`] : []
  csp.set('connect-src', [...(csp.get('connect-src') ?? []), ...extra, new URL(E2E_API_URL).origin])
  csp.set('media-src', [...(csp.get('media-src') ?? []), E2E_AUDIO_ORIGIN])
  csp.delete('upgrade-insecure-requests')
  return serializeCsp(csp)
}

async function enforce(page: Page, baseURL: string, header: string) {
  await page.addInitScript(() => {
    const seen: string[] = []
    Object.assign(globalThis, { cspBlocked: seen })
    document.addEventListener('securitypolicyviolation', (event) => {
      seen.push(`${event.effectiveDirective} ${event.blockedURI}`)
    })
  })
  await page.route(
    (url) => url.origin === new URL(baseURL).origin,
    async (route) => {
      if (route.request().resourceType() !== 'document') return route.fallback()
      const response = await route.fetch()
      await route.fulfill({ response, headers: { ...response.headers(), 'content-security-policy': header } })
    },
  )
}

const blocked = (page: Page) => page.evaluate(() => (globalThis as unknown as { cspBlocked?: string[] }).cspBlocked ?? [])

test('the whole Google round trip runs under the rendered policy, which needs only the Cognito domain in connect-src', async ({ page, baseURL }) => {
  if (!baseURL) throw new Error('baseURL is not set.')
  await mockApi(page)
  await mockCognitoDomain(page, () => ({ code: 'e2e-code' }))
  await enforce(page, baseURL, policy({ withCognitoDomain: true }))
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page).toHaveURL(/\/app\/train$/)
  expect(await blocked(page)).toEqual([])
})

test('without the Cognito domain in connect-src the code exchange is blocked, so nobody is signed in', async ({ page, baseURL }) => {
  if (!baseURL) throw new Error('baseURL is not set.')
  await mockApi(page)
  await mockCognitoDomain(page, () => ({ code: 'e2e-code' }))
  await enforce(page, baseURL, policy({ withCognitoDomain: false }))
  await page.goto('/sign-in')
  await page.getByRole('button', { name: 'Continue with Google' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Sign in did not finish' })).toBeVisible({ timeout: 15_000 })
  expect(await blocked(page)).toContain(`connect-src https://${E2E_OAUTH_DOMAIN}/oauth2/token`)
})
