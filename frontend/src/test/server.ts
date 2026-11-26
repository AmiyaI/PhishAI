// MSW handlers derived from api/openapi.yaml. Each test can override a route
// with server.use() to exercise an error response from the contract.
import { HttpResponse, http } from 'msw/http'
import { setupServer } from 'msw/node'
import type { AnalysisRequest, AttemptResult, KnownProblemCode, Problem, ScenarioType, Verdict, WaitlistRequest } from '../api/types.ts'
import { SCENARIO_TYPES } from '../api/types.ts'
import {
  API_URL,
  DEFAULT_QUOTA,
  QUOTA_RETRY_AFTER_SECONDS,
  analysisWithXp,
  demoScenarios,
  gatewayBody,
  phishingResult,
  problemBody,
  scenarioAudio,
} from './fixtures.ts'
import { PLANNED, gradedAnswer, regularLearner, reviewItems, reviewResult, roundWith, summaryOf } from './progression.ts'

/** The user id (Cognito `sub`) of the account the tests sign in as (fakeAuth.ts TEST_USER). */
export const TEST_USER_ID = 'sub-test'

function base64Url(value: object): string {
  return btoa(JSON.stringify(value)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

/**
 * An unsigned access token shaped like Cognito's: the user in `sub`, as the client checks it
 * before sending (client.ts). `version` tells apart the tokens one user gets over time (a
 * refresh) without changing whose they are. Nothing verifies the signature: the API is mocked.
 */
export function testAccessToken(sub: string, version = 1): string {
  return `${base64Url({ alg: 'none', typ: 'JWT' })}.${base64Url({ sub, token_use: 'access', v: version })}.signature`
}

export const TEST_ACCESS_TOKEN = testAccessToken(TEST_USER_ID)

/** Whose access token a request carries (its `sub`), or null without a readable one. */
export function callerOf(request: Request): string | null {
  const payload = request.headers.get('Authorization')?.replace(/^Bearer /, '').split('.')[1]
  if (!payload) return null
  try {
    const claims = JSON.parse(atob(payload.replace(/-/g, '+').replace(/_/g, '/'))) as { sub?: unknown }
    return typeof claims.sub === 'string' ? claims.sub : null
  } catch {
    return null
  }
}

/** A problem details response from the application. */
export function problem(
  status: number,
  code: KnownProblemCode,
  extra: Pick<Partial<Problem>, 'detail' | 'requestId' | 'quota' | 'practice'> = {},
  headers: Record<string, string> = {},
): Response {
  return HttpResponse.json(problemBody(status, code, extra), {
    status,
    headers: { 'Content-Type': 'application/problem+json', ...headers },
  })
}

/** A daily quota refusal naming its limit, with its Retry-After header. */
export function quotaExceeded(
  requestId?: string,
  quota: NonNullable<Problem['quota']> = DEFAULT_QUOTA,
  retryAfterSeconds = QUOTA_RETRY_AFTER_SECONDS,
): Response {
  return problem(429, 'quota_exceeded', { quota, ...(requestId === undefined ? {} : { requestId }) }, {
    'Retry-After': String(retryAfterSeconds),
  })
}

/** A response API Gateway produced before the application ran. */
export function gatewayError(status: number, message: string): Response {
  return HttpResponse.json(gatewayBody(message), { status })
}

function isScenarioType(value: string | null): value is ScenarioType {
  return SCENARIO_TYPES.some((type) => type === value)
}

/** Signed in as the test account, with any of its tokens (a refreshed one too). */
function authorized(request: Request): boolean {
  return callerOf(request) === TEST_USER_ID
}

const unauthorized = () => gatewayError(401, 'Unauthorized')

export const handlers = [
  http.get(`${API_URL}/v1/demo/scenarios`, ({ request }) => {
    const type = new URL(request.url).searchParams.get('type')
    if (!isScenarioType(type)) return problem(400, 'validation_error')
    return HttpResponse.json({ scenarios: demoScenarios(type) })
  }),
  http.post(`${API_URL}/v1/demo/scenarios/:scenarioId/attempts`, () =>
    HttpResponse.json<AttemptResult>(phishingResult),
  ),
  http.post(`${API_URL}/v1/analyses`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as Partial<AnalysisRequest>
    if (!body.content || !/\S/.test(body.content) || body.content.length > 20000) return problem(400, 'validation_error')
    return HttpResponse.json(analysisWithXp)
  }),
  // Progression, by default: a level 3 learner with no open round whose next round starts at once.
  http.get(`${API_URL}/v1/me/progression`, ({ request }) => (authorized(request) ? HttpResponse.json(regularLearner) : unauthorized())),
  http.get(`${API_URL}/v1/rounds/current`, ({ request }) => (authorized(request) ? problem(404, 'not_found') : unauthorized())),
  http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as { roundId?: string; timeZone?: string }
    if (!body.roundId || !/^[a-z0-9-]{8,64}$/.test(body.roundId) || !body.timeZone) return problem(400, 'validation_error')
    return HttpResponse.json({ round: { ...roundWith(), id: body.roundId } }, { status: 201 })
  }),
  http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, async ({ request, params }) => {
    if (!authorized(request)) return unauthorized()
    const planned = PLANNED.find((entry) => entry.scenario.id === params['itemId'])
    if (!planned) return problem(404, 'not_found')
    const { verdict } = (await request.json()) as { verdict: Verdict }
    return HttpResponse.json(gradedAnswer(planned, verdict, regularLearner.totalXp))
  }),
  http.post(`${API_URL}/v1/rounds/:roundId/completion`, ({ request, params }) =>
    authorized(request) ? HttpResponse.json({ ...summaryOf({ xpBefore: regularLearner.totalXp }), roundId: String(params['roundId']) }) : unauthorized(),
  ),
  http.post(`${API_URL}/v1/practice-pool/items`, ({ request }) => (authorized(request) ? HttpResponse.json({ itemsNeeded: 0 }, { status: 201 }) : unauthorized())),
  http.post(`${API_URL}/v1/practice-pool/items/:itemId/audio`, ({ request }) => (authorized(request) ? HttpResponse.json(scenarioAudio) : unauthorized())),
  http.get(`${API_URL}/v1/me/reviews`, ({ request }) => (authorized(request) ? HttpResponse.json({ items: reviewItems }) : unauthorized())),
  http.post(`${API_URL}/v1/me/reviews/:itemId/answer`, async ({ request, params }) => {
    if (!authorized(request)) return unauthorized()
    const { verdict } = (await request.json()) as { verdict: Verdict }
    return HttpResponse.json(reviewResult(String(params['itemId']).includes('voice') ? 'call' : 'web', verdict))
  }),
  // Public: the same 202 for a new and an already listed address (api/openapi.yaml).
  http.post(`${API_URL}/v1/waitlist`, async ({ request }) => {
    const body = (await request.json()) as Partial<WaitlistRequest>
    if (request.headers.has('Authorization')) return problem(400, 'validation_error')
    if (typeof body.email !== 'string' || body.consentVersion !== '2026-11-25') return problem(400, 'validation_error')
    return HttpResponse.json({ status: 'received' }, { status: 202 })
  }),
]

export const server = setupServer(...handlers)
