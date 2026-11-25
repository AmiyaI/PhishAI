// MSW handlers derived from api/openapi.yaml. Each test can override a route
// with server.use() to exercise an error response from the contract.
import { HttpResponse, http } from 'msw/http'
import { setupServer } from 'msw/node'
import type { AnalysisRequest, AttemptResult, KnownProblemCode, Problem, ScenarioType, WaitlistRequest } from '../api/types.ts'
import { SCENARIO_TYPES } from '../api/types.ts'
import {
  API_URL,
  DEFAULT_QUOTA,
  QUOTA_RETRY_AFTER_SECONDS,
  analysis,
  demoScenarios,
  emailScenario,
  gatewayBody,
  phishingResult,
  problemBody,
  progress,
  scenarioAudio,
} from './fixtures.ts'

export const TEST_ACCESS_TOKEN = 'test-access-token'

/** A problem details response from the application. */
export function problem(
  status: number,
  code: KnownProblemCode,
  extra: Pick<Partial<Problem>, 'detail' | 'requestId' | 'quota'> = {},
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
  http.post(`${API_URL}/v1/scenarios`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as { type?: string }
    if (!isScenarioType(body.type ?? null)) return problem(400, 'validation_error')
    return HttpResponse.json(emailScenario, { status: 201 })
  }),
  http.post(`${API_URL}/v1/scenarios/:scenarioId/attempts`, ({ request }) =>
    authorized(request) ? HttpResponse.json<AttemptResult>(phishingResult) : unauthorized(),
  ),
  http.post(`${API_URL}/v1/scenarios/:scenarioId/audio`, ({ request }) =>
    authorized(request) ? HttpResponse.json(scenarioAudio) : unauthorized(),
  ),
  http.get(`${API_URL}/v1/me/progress`, ({ request }) =>
    authorized(request) ? HttpResponse.json(progress) : unauthorized(),
  ),
  http.post(`${API_URL}/v1/analyses`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as Partial<AnalysisRequest>
    if (!body.content || !/\S/.test(body.content) || body.content.length > 20000) return problem(400, 'validation_error')
    return HttpResponse.json(analysis)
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
