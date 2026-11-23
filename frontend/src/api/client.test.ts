import { HttpResponse, http } from 'msw/http'
import { describe, expect, it, vi } from 'vitest'
import { API_URL, analysis, demoScenarios, emailScenario, phishingResult, progress } from '../test/fixtures.ts'
import { TEST_ACCESS_TOKEN, problem, server } from '../test/server.ts'
import { ApiError, NetworkError, createApiClient } from './client.ts'

function makeClient(overrides: Partial<Parameters<typeof createApiClient>[0]> = {}) {
  return createApiClient({
    baseUrl: API_URL,
    getAccessToken: () => Promise.resolve(TEST_ACCESS_TOKEN),
    onUnauthorized: vi.fn(),
    ...overrides,
  })
}

describe('public demo calls', () => {
  it('lists demo scenarios for a channel without sending a token', async () => {
    const getAccessToken = vi.fn(() => Promise.resolve(TEST_ACCESS_TOKEN))
    let authHeader: string | null = 'unset'
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, ({ request }) => {
        authHeader = request.headers.get('Authorization')
        return HttpResponse.json({ scenarios: demoScenarios('voice') })
      }),
    )
    const scenarios = await makeClient({ getAccessToken }).listDemoScenarios('voice')
    expect(scenarios).toHaveLength(5)
    expect(authHeader).toBeNull()
    expect(getAccessToken).not.toHaveBeenCalled()
  })

  it('submits a demo answer', async () => {
    let body: unknown
    server.use(
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, async ({ request, params }) => {
        body = await request.json()
        expect(params['id']).toBe('demo-email-0001')
        return HttpResponse.json(phishingResult)
      }),
    )
    await expect(makeClient().submitDemoAttempt('demo-email-0001', 'phishing')).resolves.toEqual(phishingResult)
    expect(body).toEqual({ verdict: 'phishing' })
  })

  it('refuses a scenario id that does not match the contract pattern', async () => {
    await expect(makeClient().submitDemoAttempt('../me/progress', 'phishing')).rejects.toThrow(
      'Scenario id does not match the API contract.',
    )
  })
})

describe('signed in calls', () => {
  it('generates a scenario with the bearer token', async () => {
    await expect(makeClient().generateScenario('email')).resolves.toEqual(emailScenario)
  })

  it('submits an attempt, reads progress, fetches audio and analyzes a message', async () => {
    const client = makeClient()
    await expect(client.submitAttempt('demo-email-0001', 'legitimate')).resolves.toEqual(phishingResult)
    await expect(client.getProgress()).resolves.toEqual(progress)
    await expect(client.getScenarioAudio('demo-voice-0001')).resolves.toEqual({
      url: 'https://audio.phishai.test/clip.mp3',
      expiresInSeconds: 300,
    })
    await expect(client.analyzeMessage({ kind: 'email', content: 'Hello' })).resolves.toEqual(analysis)
  })

  it('fails without calling the API when there is no session', async () => {
    const getAccessToken = () => Promise.reject(new Error('No session'))
    const spy = vi.fn()
    server.events.on('request:start', spy)
    await expect(makeClient({ getAccessToken }).getProgress()).rejects.toThrow('No session')
    server.events.removeAllListeners()
    expect(spy).not.toHaveBeenCalled()
  })

  it('reports a 401 to onUnauthorized and throws an ApiError', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progress`, () => problem(401, 'Unauthorized')))
    const error = await makeClient({ onUnauthorized }).getProgress().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(401)
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

describe('errors', () => {
  it('parses RFC 9457 problem details', async () => {
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () =>
        problem(429, 'Too many requests', { detail: 'Daily limit reached.', requestId: 'req-7f3a' }),
      ),
    )
    const error = (await makeClient().generateScenario('web').catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(429)
    expect(error.problem).toEqual({
      type: 'about:blank',
      title: 'Too many requests',
      status: 429,
      detail: 'Daily limit reached.',
      requestId: 'req-7f3a',
    })
    expect(error.requestId).toBe('req-7f3a')
  })

  it('keeps the status when the error body is not a problem document', async () => {
    server.use(http.post(`${API_URL}/v1/analyses`, () => new HttpResponse('Bad gateway', { status: 502 })))
    const error = (await makeClient()
      .analyzeMessage({ kind: 'url', content: 'https://example.com' })
      .catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(502)
    expect(error.problem).toBeNull()
  })

  it('rejects a success response that is not JSON', async () => {
    server.use(http.get(`${API_URL}/v1/me/progress`, () => new HttpResponse('<html></html>', { status: 200 })))
    const error = (await makeClient().getProgress().catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.message).toBe('The API returned a response that is not JSON.')
  })

  it('wraps network failures in a NetworkError', async () => {
    server.use(http.get(`${API_URL}/v1/demo/scenarios`, () => HttpResponse.error()))
    await expect(makeClient().listDemoScenarios('email')).rejects.toBeInstanceOf(NetworkError)
  })

  it('times out slow requests', async () => {
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 200))
        return HttpResponse.json({ scenarios: [] })
      }),
    )
    const error = await makeClient({ timeoutMs: 20 })
      .listDemoScenarios('email')
      .catch((e: unknown) => e)
    expect(error).toBeInstanceOf(NetworkError)
    expect((error as NetworkError).message).toBe('The request timed out.')
  })
})
