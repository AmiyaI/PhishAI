import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Locator, type Page, type Route } from '@playwright/test'
import { readFileSync } from 'node:fs'
import type { AttemptResult, KnownProblemCode, ProblemQuota, Scenario, ScenarioType, Verdict } from '../src/api/types.ts'
import {
  BUSY_RETRY_AFTER_SECONDS,
  DEFAULT_QUOTA,
  QUOTA_RETRY_AFTER_SECONDS,
  analysis,
  demoScenarios,
  emailScenario,
  gatewayBody,
  legitimateResult,
  missedResult,
  phishingResult,
  problemBody,
  progress,
} from '../src/test/fixtures.ts'
import { graded, organizationsById, served, type OrganizationsFixture, type StoredScenario } from '../src/test/served.ts'
import { E2E_API_URL, E2E_COGNITO } from './env.ts'

type Handler = (route: Route) => Promise<void>

function backendJson(path: string): unknown {
  return JSON.parse(readFileSync(new URL(`../../backend/${path}`, import.meta.url), 'utf8'))
}

/** Every company as the API describes it (backend organizations.py, mirrored by this fixture). */
export const ORGANIZATIONS = organizationsById(backendJson('tests/fixtures/organizations.json') as OrganizationsFixture)

/** The demo pool exactly as it ships with the backend, with real companies. */
export const SHIPPED_DEMO = backendJson('src/phishai/data/demo_scenarios.json') as StoredScenario[]

/** Serves the shipped demo pool as the API does: views to list, graded from the stored answer. */
function shippedDemo(route: Route, method: string, path: string, url: URL) {
  if (method === 'GET') {
    const type = url.searchParams.get('type') as ScenarioType
    return json(route, { scenarios: SHIPPED_DEMO.filter((s) => s.type === type).map((s) => served(s, ORGANIZATIONS)) })
  }
  const id = path.split('/')[4]
  const stored = SHIPPED_DEMO.find((s) => s.id === id)
  if (!stored) return problem(route, 404, 'not_found')
  const { verdict } = route.request().postDataJSON() as { verdict: Verdict }
  return json(route, graded(stored, verdict))
}

export type ApiOverrides = Partial<{
  /** Serve the real demo pool instead of the invented fixtures. */
  demo: 'shipped'
  generate: Handler
  attempt: Handler
  analyze: Handler
  progress: Handler
  audio: Handler
  waitlist: Handler
}>

/**
 * The CORS headers the HTTP API sends (infra/api.tf cors_configuration). The
 * browser hides every response header not listed in expose-headers from a
 * cross-origin page, so Retry-After is only readable because it is exposed.
 */
function cors(route: Route): Record<string, string> {
  const origin = route.request().headers().origin
  return origin ? { 'access-control-allow-origin': origin, 'access-control-expose-headers': 'retry-after' } : {}
}

export function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: 'application/json', headers: cors(route), body: JSON.stringify(body) })
}

/** A problem details response from the application. */
export function problem(route: Route, status: number, code: KnownProblemCode, requestId = 'req-e2e', headers: Record<string, string> = {}) {
  return route.fulfill({
    status,
    contentType: 'application/problem+json',
    headers: { ...cors(route), ...headers },
    body: JSON.stringify(problemBody(status, code, { requestId })),
  })
}

/** A daily quota refusal naming its limit, with its Retry-After header. */
export function quotaExceeded(route: Route, requestId = 'req-e2e', quota: ProblemQuota = DEFAULT_QUOTA) {
  return route.fulfill({
    status: 429,
    contentType: 'application/problem+json',
    headers: { ...cors(route), 'Retry-After': String(QUOTA_RETRY_AFTER_SECONDS) },
    body: JSON.stringify(problemBody(429, 'quota_exceeded', { requestId, quota })),
  })
}

/** Storage stayed busy: nothing was saved or counted, retry after Retry-After seconds. */
export function serviceUnavailable(route: Route, requestId = 'req-e2e') {
  return problem(route, 503, 'service_unavailable', requestId, { 'Retry-After': String(BUSY_RETRY_AFTER_SECONDS) })
}

/** A response API Gateway produced itself. */
export function gatewayError(route: Route, status: number, message: string) {
  return json(route, gatewayBody(message), status)
}

const DEMO_RESULTS: AttemptResult[] = [phishingResult, missedResult, legitimateResult, phishingResult, phishingResult]

/**
 * Serves the contract's responses for every API route, and fails the test if
 * the app calls Cognito: signed in tests use a stored session instead.
 */
export async function mockApi(page: Page, overrides: ApiOverrides = {}) {
  let demoCall = 0
  await page.route(`${E2E_API_URL}/**`, async (route) => {
    const url = new URL(route.request().url())
    const method = route.request().method()
    const path = url.pathname

    if (overrides.demo === 'shipped' && path.startsWith('/v1/demo/scenarios')) {
      return shippedDemo(route, method, path, url)
    }
    if (method === 'GET' && path === '/v1/demo/scenarios') {
      const type = url.searchParams.get('type') as ScenarioType
      return json(route, { scenarios: demoScenarios(type) })
    }
    if (method === 'POST' && /^\/v1\/demo\/scenarios\/[^/]+\/attempts$/.test(path)) {
      return json(route, DEMO_RESULTS[demoCall++ % DEMO_RESULTS.length])
    }
    if (method === 'POST' && path === '/v1/scenarios') {
      return overrides.generate ? overrides.generate(route) : json(route, emailScenario, 201)
    }
    if (method === 'POST' && /^\/v1\/scenarios\/[^/]+\/attempts$/.test(path)) {
      return overrides.attempt ? overrides.attempt(route) : json(route, phishingResult)
    }
    if (method === 'POST' && /^\/v1\/scenarios\/[^/]+\/audio$/.test(path)) {
      return overrides.audio ? overrides.audio(route) : problem(route, 409, 'conflict')
    }
    if (method === 'GET' && path === '/v1/me/progress') {
      return overrides.progress ? overrides.progress(route) : json(route, progress)
    }
    if (method === 'POST' && path === '/v1/analyses') {
      return overrides.analyze ? overrides.analyze(route) : json(route, analysis)
    }
    if (method === 'POST' && path === '/v1/waitlist') {
      return overrides.waitlist ? overrides.waitlist(route) : json(route, { status: 'received' }, 202)
    }
    return problem(route, 404, 'not_found')
  })
  await page.route(/cognito-idp\..*\.amazonaws\.com/, (route) =>
    route.fulfill({ status: 400, contentType: 'application/json', body: '{"__type":"UnexpectedCall"}' }),
  )
}

/** A Cognito answer: a success body, or an error by its exception name. */
export type CognitoAnswer = { body: object } | { error: string; message?: string }

/**
 * Answers the user pool's API by operation (the X-Amz-Target of each call, such as
 * SignUp or ConfirmSignUp), the way Cognito does, for tests about sign up and the steps
 * of an existing account. Registered after mockApi, so it takes over from mockApi's
 * refusal; an operation it does not name still fails the call. Returns the operations
 * the page called, in order.
 */
export async function mockCognito(page: Page, answers: Partial<Record<string, CognitoAnswer>>): Promise<string[]> {
  const calls: string[] = []
  await page.route(/cognito-idp\..*\.amazonaws\.com/, async (route) => {
    const operation = (route.request().headers()['x-amz-target'] ?? '').replace('AWSCognitoIdentityProviderService.', '')
    calls.push(operation)
    const answer = answers[operation] ?? { error: 'UnexpectedCall' }
    if ('body' in answer) {
      await route.fulfill({ status: 200, contentType: 'application/x-amz-json-1.1', body: JSON.stringify(answer.body) })
      return
    }
    await route.fulfill({
      status: 400,
      contentType: 'application/x-amz-json-1.1',
      headers: { 'x-amzn-errortype': `${answer.error}:` },
      body: JSON.stringify({ __type: answer.error, message: answer.message ?? answer.error }),
    })
  })
  return calls
}

/** Where Cognito says it sent a code. */
export const CODE_SENT = { CodeDeliveryDetails: { AttributeName: 'email', DeliveryMedium: 'EMAIL', Destination: 'd***@example.com' } }

function base64Url(value: object): string {
  return Buffer.from(JSON.stringify(value)).toString('base64url')
}

function fakeJwt(payload: object): string {
  return `${base64Url({ alg: 'none', typ: 'JWT' })}.${base64Url(payload)}.signature`
}

export type E2eUser = { sub: string; email: string }
export const DANA: E2eUser = { sub: 'e2e-user-sub', email: 'dana@example.com' }

const COGNITO_PREFIX = `CognitoIdentityServiceProvider.${E2E_COGNITO.clientId}`

/** The localStorage entries Amplify writes for a signed in user, so the real Amplify code reads them. */
function sessionEntries({ sub: username, email }: E2eUser): Record<string, string> {
  const now = Math.floor(Date.now() / 1000)
  const claims = { sub: username, iat: now, exp: now + 3600, iss: `https://cognito-idp.${E2E_COGNITO.region}.amazonaws.com/${E2E_COGNITO.userPoolId}` }
  return {
    [`${COGNITO_PREFIX}.LastAuthUser`]: username,
    [`${COGNITO_PREFIX}.${username}.accessToken`]: fakeJwt({ ...claims, token_use: 'access', client_id: E2E_COGNITO.clientId, username }),
    [`${COGNITO_PREFIX}.${username}.idToken`]: fakeJwt({ ...claims, token_use: 'id', aud: E2E_COGNITO.clientId, email }),
    [`${COGNITO_PREFIX}.${username}.clockDrift`]: '0',
    [`${COGNITO_PREFIX}.${username}.signInDetails`]: JSON.stringify({ loginId: email, authFlowType: 'USER_SRP_AUTH' }),
  }
}

/**
 * Stores a session the way Amplify does, so the real Amplify code reads it.
 * The tokens are unsigned; the API is mocked, so nothing verifies them.
 */
export async function signIn(page: Page, user: E2eUser = DANA) {
  // Seed once per tab, so a reload after signing out behaves like a real browser.
  await page.addInitScript((items) => {
    if (window.sessionStorage.getItem('e2e-session-seeded')) return
    window.sessionStorage.setItem('e2e-session-seeded', 'yes')
    for (const [key, value] of Object.entries(items)) window.localStorage.setItem(key, value)
  }, sessionEntries(user))
}

/**
 * Signs another account in from this page, as a second tab of the same browser
 * would: the shared localStorage changes, and every other page of the context
 * gets a `storage` event.
 */
export async function switchAccount(page: Page, user: E2eUser) {
  await page.evaluate(
    ({ prefix, items }) => {
      for (const key of Object.keys(window.localStorage)) if (key.startsWith(prefix)) window.localStorage.removeItem(key)
      for (const [key, value] of Object.entries(items)) window.localStorage.setItem(key, value)
    },
    { prefix: COGNITO_PREFIX, items: sessionEntries(user) },
  )
}

/** Who a request's bearer token says is calling (the unsigned test tokens carry the user in `sub`). */
export function callerOf(route: Route): string | null {
  const token = route.request().headers().authorization?.replace(/^Bearer /, '')
  const payload = token?.split('.')[1]
  return payload ? (JSON.parse(Buffer.from(payload, 'base64url').toString()) as { sub?: string }).sub ?? null : null
}

/** Scrolls through the page so every scroll reveal has played, then returns to the top. */
export async function revealAll(page: Page) {
  await page.evaluate(async () => {
    const step = window.innerHeight / 2
    for (let y = 0; y <= document.documentElement.scrollHeight; y += step) {
      window.scrollTo({ top: y, behavior: 'instant' })
      await new Promise((resolve) => setTimeout(resolve, 60))
    }
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
    await new Promise((resolve) => setTimeout(resolve, 900))
    window.scrollTo({ top: 0, behavior: 'instant' })
  })
}

/**
 * Fails on any axe violation. The assertion compares rule ids and targets only;
 * the full results go into the report when it fails, for debugging.
 */
export async function expectAccessible(page: Page) {
  await revealAll(page)
  // Entrances hold while their section is off screen and finish once it is back: measure
  // the settled page, not a fade in progress. Loops run on, so only finite ones count.
  await expect
    .poll(() =>
      page.evaluate(
        () =>
          document
            .getAnimations()
            .filter((animation) => animation.playState === 'running' && animation.effect?.getTiming().iterations !== Number.POSITIVE_INFINITY).length,
      ),
    )
    .toBe(0)
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  if (results.violations.length > 0) {
    await test.info().attach('axe-results', { body: JSON.stringify(results, null, 2), contentType: 'application/json' })
  }
  expect(results.violations.map((violation) => ({ id: violation.id, targets: violation.nodes.map((node) => node.target) }))).toEqual([])
}

export async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(0)
}

export const generatedScenario: Scenario = { ...emailScenario, id: 'gen-email-77f2c1' }

const DEMO_TAB: Record<ScenarioType, string> = { email: 'Email', voice: 'Phone call', web: 'Website' }

/** Shows one scenario as the demo's only one in its channel, in a fresh document, and returns it. */
export async function showDemoScenario(page: Page, scenario: Scenario): Promise<Locator> {
  await page.route(`${E2E_API_URL}/v1/demo/scenarios?type=${scenario.type}`, (route) => json(route, { scenarios: [scenario] }))
  // A fresh document: the demo caches what it listed.
  await page.goto('about:blank')
  await page.goto('/#demo')
  const demo = page.getByRole('region', { name: 'Phishing or legitimate?' })
  await demo.getByRole('tab', { name: DEMO_TAB[scenario.type] }).click()
  const article = demo.getByRole('article')
  await expect(article).toBeVisible()
  return article
}
