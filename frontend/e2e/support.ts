import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Locator, type Page, type Route } from '@playwright/test'
import { readFileSync } from 'node:fs'
import type { AttemptResult, KnownProblemCode, Practice, ProblemQuota, Scenario, ScenarioType, Verdict } from '../src/api/types.ts'
import {
  BUSY_RETRY_AFTER_SECONDS,
  DEFAULT_QUOTA,
  QUOTA_RETRY_AFTER_SECONDS,
  demoScenarios,
  emailScenario,
  gatewayBody,
  legitimateResult,
  missedResult,
  phishingResult,
  problemBody,
} from '../src/test/fixtures.ts'
import { FakeLearner, plannedRound, type Answer, type LearnerSetup } from './learner.ts'
import type { FakeTeam } from '../src/test/teamApi.ts'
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
  /** The learner the progression routes answer for (a level 3 regular with a round ready by default). */
  learner: FakeLearner
  analyze: Handler
  progression: Handler
  currentRound: Handler
  start: Handler
  answer: Handler
  complete: Handler
  fill: Handler
  poolAudio: Handler
  reviews: Handler
  reviewAnswer: Handler
  waitlist: Handler
  /** The team routes' stand in, for the build with teams. Without it a team request is one nothing serves. */
  team: FakeTeam
  /** Fail the test on a request nothing serves (the default). Only a test of that very check turns it off. */
  strict: boolean
  /** The test is about the static page the build wrote, before the app replaces it (swap, app-ready): navigations do not wait for the app. */
  staticPage: boolean
}>

/**
 * The public pages arrive as static HTML that the app replaces in one step once it is ready (src/main.tsx). A test written for
 * the live app must not act on the static page, which a swap detaches under it. So, here, once, a navigation (goto, reload) that
 * waits for more than the first byte also waits for the app (`data-app-ready`, src/app/AppReady.tsx), whatever page it loads.
 * Every spec that uses mockApi has it; a spec that does not calls this itself. Tests of the static state opt out
 * (`mockApi(page, { staticPage: true })`) and wait for what they mean.
 */
export function liveApp(page: Page): void {
  const READY = 'html[data-app-ready]'
  const ready = async (options: { waitUntil?: string } | undefined) => {
    if (options?.waitUntil === 'commit') return
    await page.waitForSelector(READY, { state: 'attached', timeout: 30_000 })
  }
  const goto = page.goto.bind(page)
  page.goto = async (url, options) => {
    const response = await goto(url, options)
    // Only the app's own pages become ready: about:blank (a fresh document between tests) and data: pages never do.
    if (!/^(about|data|blob):/i.test(url)) await ready(options)
    return response
  }
  const reload = page.reload.bind(page)
  page.reload = async (options) => {
    const response = await reload(options)
    await ready(options)
    return response
  }
}

/** A learner for mockApi, playing the shipped demo scenarios as a round (`items`: which ones, in order). */
export function learner(setup: LearnerSetup = {}, items?: readonly string[]): FakeLearner {
  return new FakeLearner(plannedRound(SHIPPED_DEMO, ORGANIZATIONS, items), setup)
}

/** Which override, if any, a progression request is for. */
function progressionRoute(method: string, path: string): keyof ApiOverrides | null {
  if (method === 'GET' && path === '/v1/me/progression') return 'progression'
  if (method === 'GET' && path === '/v1/rounds/current') return 'currentRound'
  if (method === 'POST' && path === '/v1/rounds') return 'start'
  if (method === 'POST' && /^\/v1\/rounds\/[^/]+\/items\/[^/]+\/answer$/.test(path)) return 'answer'
  if (method === 'POST' && /^\/v1\/rounds\/[^/]+\/completion$/.test(path)) return 'complete'
  if (method === 'POST' && path === '/v1/practice-pool/items') return 'fill'
  if (method === 'POST' && /^\/v1\/practice-pool\/items\/[^/]+\/audio$/.test(path)) return 'poolAudio'
  if (method === 'GET' && path === '/v1/me/reviews') return 'reviews'
  if (method === 'POST' && /^\/v1\/me\/reviews\/[^/]+\/answer$/.test(path)) return 'reviewAnswer'
  return null
}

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
export function problem(
  route: Route,
  status: number,
  code: KnownProblemCode,
  requestId = 'req-e2e',
  headers: Record<string, string> = {},
  practice?: Practice,
) {
  return route.fulfill({
    status,
    contentType: 'application/problem+json',
    headers: { ...cors(route), ...headers },
    body: JSON.stringify(problemBody(status, code, { requestId, ...(practice ? { practice } : {}) })),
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

/** Storage stayed busy: nothing was saved, retry after Retry-After seconds. */
export function serviceUnavailable(route: Route, requestId = 'req-e2e') {
  return problem(route, 503, 'service_unavailable', requestId, { 'Retry-After': String(BUSY_RETRY_AFTER_SECONDS) })
}

/** A response API Gateway produced itself. */
export function gatewayError(route: Route, status: number, message: string) {
  return json(route, gatewayBody(message), status)
}

/** Sends what the fake answered: a body, or the problem the contract names (with its quota or Retry-After). */
export function respond(route: Route, answer: Answer) {
  if (answer.status < 400) return json(route, answer.body, answer.status)
  const { code, practice } = answer.body as { code: KnownProblemCode; practice?: Practice }
  if (answer.quota) return quotaExceeded(route, 'req-e2e', answer.quota)
  if (answer.status === 503) return serviceUnavailable(route)
  return problem(route, answer.status, code, 'req-e2e', {}, practice)
}

/** A request nothing serves: answered 404, and the test that made it fails. */
function unrecognised(route: Route, fake: FakeLearner, strict = true) {
  const request = route.request()
  const call = { method: request.method(), path: new URL(request.url()).pathname, body: bodyOf(route) }
  fake.unrecognised.push(call)
  if (strict) expect.soft(call, `the site made an API request nothing serves: ${call.method} ${call.path}`).toBeUndefined()
  return problem(route, 404, 'not_found')
}

const DEMO_RESULTS: AttemptResult[] = [phishingResult, missedResult, legitimateResult, phishingResult, phishingResult]

/** The request body as JSON, or null when there is none (a completion carries no body). */
function bodyOf(route: Route): unknown {
  try {
    return route.request().postDataJSON() as unknown
  } catch {
    return null
  }
}

/**
 * Serves the contract's responses for every API route, and fails the test if
 * the app calls Cognito: signed in tests use a stored session instead.
 *
 * Every request is recorded in `learner.calls` before anything decides how to answer it,
 * so a test can assert on what the site called, including routes nothing here serves
 * (a call to an endpoint the contract retired must show up there). A request no route
 * serves fails the test that made it, with the request in the message, and is answered 404.
 */
export async function mockApi(page: Page, overrides: ApiOverrides = {}): Promise<FakeLearner> {
  if (!overrides.staticPage) liveApp(page)
  let demoCall = 0
  const fake = overrides.learner ?? learner()
  await page.route(`${E2E_API_URL}/**`, async (route) => {
    const url = new URL(route.request().url())
    const method = route.request().method()
    const path = url.pathname
    fake.record({ method, path, body: bodyOf(route) })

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
    const operation = progressionRoute(method, path)
    if (operation) {
      const override = overrides[operation] as Handler | undefined
      if (override) return override(route)
      const answer = fake.route({ method, path, body: bodyOf(route) })
      if (!answer) return unrecognised(route, fake, overrides.strict)
      return respond(route, answer)
    }
    if (method === 'POST' && path === '/v1/analyses') {
      return overrides.analyze ? overrides.analyze(route) : json(route, fake.analyze())
    }
    if (method === 'POST' && path === '/v1/waitlist') {
      return overrides.waitlist ? overrides.waitlist(route) : json(route, { status: 'received' }, 202)
    }
    if (overrides.team && /^\/v1\/team(\/|$)/.test(path)) {
      return respond(route, overrides.team.answer(method, path, (bodyOf(route) ?? {}) as Record<string, unknown>, url.searchParams))
    }
    return unrecognised(route, fake, overrides.strict)
  })
  await page.route(/cognito-idp\..*\.amazonaws\.com/, (route) =>
    route.fulfill({ status: 400, contentType: 'application/json', body: '{"__type":"UnexpectedCall"}' }),
  )
  return fake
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
function sessionEntries({ sub: username, email }: E2eUser, at = Date.now()): Record<string, string> {
  const now = Math.floor(at / 1000)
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
 * `at` is when the session began, for a page whose clock the test sets.
 */
export async function signIn(page: Page, user: E2eUser = DANA, at?: number) {
  // Seed once per tab, so a reload after signing out behaves like a real browser.
  await page.addInitScript((items) => {
    if (window.sessionStorage.getItem('e2e-session-seeded')) return
    window.sessionStorage.setItem('e2e-session-seeded', 'yes')
    for (const [key, value] of Object.entries(items)) window.localStorage.setItem(key, value)
  }, sessionEntries(user, at))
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
    // Let the sections see they are back on screen (their observers report on the next frames), so an
    // entrance held off screen is running again before anyone waits for the animations to settle.
    for (let frame = 0; frame < 3; frame++) await new Promise((resolve) => requestAnimationFrame(resolve))
    await new Promise((resolve) => setTimeout(resolve, 100))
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

/**
 * The floating header holds its contrast over whatever scrolls beneath it: a light simulated
 * email in the dark theme is the hard case. Scrolls the page in steps, so the header sits over
 * every part of it (the frame's light body included), and checks the header's text at each.
 * `floating` names another bar that floats over the content the same way (the round bar).
 */
export async function expectHeaderContrastOverContent(page: Page, floating = 'header') {
  const height = await page.evaluate(() => document.documentElement.scrollHeight - window.innerHeight)
  const failures: unknown[] = []
  for (let y = 0; y <= Math.max(0, height); y += 120) {
    await page.evaluate((top) => {
      window.scrollTo({ top, behavior: 'instant' })
    }, y)
    const results = await new AxeBuilder({ page }).include(floating).withRules(['color-contrast']).analyze()
    for (const violation of results.violations) failures.push({ at: y, id: violation.id, targets: violation.nodes.map((node) => node.target) })
  }
  expect(failures).toEqual([])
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
