// MSW handlers derived from api/openapi.yaml. Each test can override a route
// with server.use() to exercise an error response from the contract.
import { HttpResponse, http } from 'msw/http'
import { setupServer } from 'msw/node'
import type { AnalysisRequest, AttemptResult, Problem, ProblemCode, ScenarioType, Verdict } from '../api/types.ts'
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

export const TEST_ACCESS_TOKEN = 'test-access-token'

/** A problem details response from the application. */
export function problem(
  status: number,
  code: ProblemCode,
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

function authorized(request: Request): boolean {
  return request.headers.get('Authorization') === `Bearer ${TEST_ACCESS_TOKEN}`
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
]

export const server = setupServer(...handlers)
