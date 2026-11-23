// MSW handlers derived from api/openapi.yaml. Each test can override a route
// with server.use() to exercise an error response from the contract.
import { HttpResponse, http } from 'msw/http'
import { setupServer } from 'msw/node'
import type { AnalysisRequest, AttemptResult, Problem, ScenarioType } from '../api/types.ts'
import { SCENARIO_TYPES } from '../api/types.ts'
import { API_URL, analysis, demoScenarios, emailScenario, phishingResult, progress } from './fixtures.ts'

export const TEST_ACCESS_TOKEN = 'test-access-token'

export function problem(status: number, title: string, extra: Partial<Problem> = {}): Response {
  const body: Problem = { type: 'about:blank', title, status, ...extra }
  return HttpResponse.json(body, { status, headers: { 'Content-Type': 'application/problem+json' } })
}

function isScenarioType(value: string | null): value is ScenarioType {
  return SCENARIO_TYPES.some((type) => type === value)
}

function authorized(request: Request): boolean {
  return request.headers.get('Authorization') === `Bearer ${TEST_ACCESS_TOKEN}`
}

const unauthorized = () => problem(401, 'Unauthorized')

export const handlers = [
  http.get(`${API_URL}/v1/demo/scenarios`, ({ request }) => {
    const type = new URL(request.url).searchParams.get('type')
    if (!isScenarioType(type)) return problem(400, 'Bad request')
    return HttpResponse.json({ scenarios: demoScenarios(type) })
  }),
  http.post(`${API_URL}/v1/demo/scenarios/:scenarioId/attempts`, () =>
    HttpResponse.json<AttemptResult>(phishingResult),
  ),
  http.post(`${API_URL}/v1/scenarios`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as { type?: string }
    if (!isScenarioType(body.type ?? null)) return problem(400, 'Bad request')
    return HttpResponse.json(emailScenario, { status: 201 })
  }),
  http.post(`${API_URL}/v1/scenarios/:scenarioId/attempts`, ({ request }) =>
    authorized(request) ? HttpResponse.json<AttemptResult>(phishingResult) : unauthorized(),
  ),
  http.get(`${API_URL}/v1/scenarios/:scenarioId/audio`, ({ request }) =>
    authorized(request)
      ? HttpResponse.json({ url: 'https://audio.phishai.test/clip.mp3', expiresInSeconds: 300 })
      : unauthorized(),
  ),
  http.get(`${API_URL}/v1/me/progress`, ({ request }) =>
    authorized(request) ? HttpResponse.json(progress) : unauthorized(),
  ),
  http.post(`${API_URL}/v1/analyses`, async ({ request }) => {
    if (!authorized(request)) return unauthorized()
    const body = (await request.json()) as Partial<AnalysisRequest>
    if (!body.content || body.content.length > 20000) return problem(400, 'Bad request')
    return HttpResponse.json(analysis)
  }),
]

export const server = setupServer(...handlers)
