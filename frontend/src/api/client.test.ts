import { HttpResponse, http } from 'msw/http'
import { describe, expect, it, vi } from 'vitest'
import {
  API_URL,
  BUSY_RETRY_AFTER_SECONDS,
  QUOTA_RETRY_AFTER_SECONDS,
  analysis,
  demoScenarios,
  emailScenario,
  phishingResult,
  problemBody,
  progress,
  scenarioAudio,
} from '../test/fixtures.ts'
import { TEST_ACCESS_TOKEN, gatewayError, problem, quotaExceeded, server } from '../test/server.ts'
import { AuthError } from '../auth/errors.ts'
import { ApiError, ContractError, NetworkError, createApiClient } from './client.ts'

function makeClient(overrides: Partial<Parameters<typeof createApiClient>[0]> = {}) {
  return createApiClient({
    baseUrl: API_URL,
    getAccessToken: () => Promise.resolve(TEST_ACCESS_TOKEN),
    onUnauthorized: vi.fn(),
    sessionId: () => 'user-a',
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

  it('submits an attempt, reads progress, creates audio and analyzes a message', async () => {
    const client = makeClient()
    await expect(client.submitAttempt('demo-email-0001', 'legitimate')).resolves.toEqual(phishingResult)
    await expect(client.getProgress()).resolves.toEqual(progress)
    await expect(client.createScenarioAudio('gen-voice-0001')).resolves.toEqual(scenarioAudio)
    await expect(client.analyzeMessage({ kind: 'email', content: 'Hello' })).resolves.toEqual(analysis)
  })

  it('creates scenario audio with POST and no body (createScenarioAudio)', async () => {
    let seen: { method: string; body: string; auth: string | null } | null = null
    server.use(
      http.all(`${API_URL}/v1/scenarios/:id/audio`, async ({ request }) => {
        seen = { method: request.method, body: await request.text(), auth: request.headers.get('Authorization') }
        return HttpResponse.json(scenarioAudio)
      }),
    )
    await makeClient().createScenarioAudio('gen-voice-0001')
    expect(seen).toEqual({ method: 'POST', body: '', auth: `Bearer ${TEST_ACCESS_TOKEN}` })
  })

  it('fails without calling the API when there is no session', async () => {
    const getAccessToken = () => Promise.reject(new Error('No session'))
    const spy = vi.fn()
    server.events.on('request:start', spy)
    await expect(makeClient({ getAccessToken }).getProgress()).rejects.toThrow('No session')
    server.events.removeAllListeners()
    expect(spy).not.toHaveBeenCalled()
  })

  it('ends the session when the token cannot be read because the session is over', async () => {
    const onUnauthorized = vi.fn()
    const getAccessToken = () => Promise.reject(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
    const spy = vi.fn()
    server.events.on('request:start', spy)
    await expect(makeClient({ getAccessToken, onUnauthorized }).getProgress()).rejects.toMatchObject({ code: 'signed-out' })
    server.events.removeAllListeners()
    expect(spy).not.toHaveBeenCalled()
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('keeps the session when the token cannot be read for a transient reason', async () => {
    const onUnauthorized = vi.fn()
    const getAccessToken = () => Promise.reject(new AuthError('network', 'Could not reach the sign in service.'))
    await expect(makeClient({ getAccessToken, onUnauthorized }).getProgress()).rejects.toMatchObject({ code: 'network' })
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('reports a gateway 401 to onUnauthorized and keeps its message', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progress`, () => gatewayError(401, 'Unauthorized')))
    const error = (await makeClient({ onUnauthorized }).getProgress().catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(401)
    expect(error.problem).toBeNull()
    expect(error.code).toBeNull()
    expect(error.gateway).toEqual({ message: 'Unauthorized' })
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('also treats an application 401 (unauthenticated problem) as an ended session', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progress`, () => problem(401, 'unauthenticated')))
    const error = (await makeClient({ onUnauthorized }).getProgress().catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('unauthenticated')
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

describe('a response that belongs to a previous session', () => {
  it('does not end the current session when a delayed 401 comes from the session that sent it', async () => {
    const onUnauthorized = vi.fn()
    let current = 'user-a'
    server.use(
      http.get(`${API_URL}/v1/me/progress`, () => {
        current = 'user-b' // the account changes while the request is in flight
        return gatewayError(401, 'Unauthorized')
      }),
    )
    const error = (await makeClient({ onUnauthorized, sessionId: () => current }).getProgress().catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(401)
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('does not end the current session when the old session fails to read its token after the account changed', async () => {
    const onUnauthorized = vi.fn()
    let current = 'user-a'
    const getAccessToken = () => {
      current = 'user-b'
      return Promise.reject(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
    }
    await expect(makeClient({ getAccessToken, onUnauthorized, sessionId: () => current }).getProgress()).rejects.toMatchObject({
      code: 'signed-out',
    })
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('still ends the session when the 401 answers a request sent under the current one', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progress`, () => gatewayError(401, 'Unauthorized')))
    await makeClient({ onUnauthorized, sessionId: () => 'user-b' }).getProgress().catch(() => undefined)
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

describe('errors', () => {
  it('parses RFC 9457 problem details with their code', async () => {
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () =>
        problem(422, 'content_blocked', { detail: 'The request was blocked.', requestId: 'req-7f3a' }),
      ),
    )
    const error = (await makeClient().generateScenario('web').catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(422)
    expect(error.code).toBe('content_blocked')
    expect(error.problem).toEqual({
      type: 'urn:phishai:problem:content_blocked',
      title: 'Content blocked',
      status: 422,
      code: 'content_blocked',
      detail: 'The request was blocked.',
      requestId: 'req-7f3a',
    })
    expect(error.requestId).toBe('req-7f3a')
    expect(error.retryAfterSeconds).toBeNull()
  })

  it('reads Retry-After on quota_exceeded', async () => {
    server.use(http.post(`${API_URL}/v1/analyses`, () => quotaExceeded('req-q')))
    const error = (await makeClient()
      .analyzeMessage({ kind: 'sms', content: 'Hi' })
      .catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(429)
    expect(error.code).toBe('quota_exceeded')
    expect(error.retryAfterSeconds).toBe(QUOTA_RETRY_AFTER_SECONDS)
    expect(error.receivedAt).toBeInstanceOf(Date)
    expect(error.quota).toEqual({ kind: 'model', scope: 'user' })
  })

  it('reads which limit refused the call', async () => {
    server.use(http.post(`${API_URL}/v1/analyses`, () => quotaExceeded('req-q', { kind: 'model', scope: 'global' })))
    const error = (await makeClient()
      .analyzeMessage({ kind: 'sms', content: 'Hi' })
      .catch((e: unknown) => e)) as ApiError
    expect(error.quota).toEqual({ kind: 'model', scope: 'global' })
    expect(error.problem?.quota).toEqual({ kind: 'model', scope: 'global' })
  })

  it.each([
    ['an unknown scope', { kind: 'model', scope: 'team' }],
    ['an unknown kind', { kind: 'video', scope: 'user' }],
    ['a missing scope', { kind: 'model' }],
    ['not an object', 'user'],
  ])('does not trust a problem whose quota has %s', async (_, quota) => {
    server.use(
      http.post(`${API_URL}/v1/analyses`, () =>
        HttpResponse.json(
          { ...problemBody(429, 'quota_exceeded'), quota },
          { status: 429, headers: { 'Content-Type': 'application/problem+json', 'Retry-After': '60' } },
        ),
      ),
    )
    const error = (await makeClient()
      .analyzeMessage({ kind: 'sms', content: 'Hi' })
      .catch((e: unknown) => e)) as ApiError
    expect(error).not.toBeInstanceOf(ContractError)
    expect(error.problem).toBeNull()
    expect(error.quota).toBeNull()
  })

  it('reads Retry-After on service_unavailable', async () => {
    server.use(
      http.post(`${API_URL}/v1/scenarios/:id/attempts`, () =>
        problem(503, 'service_unavailable', { requestId: 'req-busy' }, { 'Retry-After': String(BUSY_RETRY_AFTER_SECONDS) }),
      ),
    )
    const error = (await makeClient()
      .submitAttempt('gen-email-4c1d2e', 'phishing')
      .catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(503)
    expect(error.code).toBe('service_unavailable')
    expect(error.retryAfterSeconds).toBe(BUSY_RETRY_AFTER_SECONDS)
  })

  it('ignores Retry-After on codes that do not define it', async () => {
    server.use(http.post(`${API_URL}/v1/analyses`, () => problem(502, 'upstream_error', {}, { 'Retry-After': '30' })))
    const error = (await makeClient()
      .analyzeMessage({ kind: 'sms', content: 'Hi' })
      .catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('upstream_error')
    expect(error.retryAfterSeconds).toBeNull()
  })

  it.each([
    ['missing', undefined],
    ['zero', '0'],
    ['negative', '-5'],
    ['fractional', '1.5'],
    ['an HTTP date', 'Wed, 21 Oct 2026 07:28:00 GMT'],
  ])('leaves retryAfterSeconds null when Retry-After is %s', async (_, header) => {
    server.use(
      http.post(`${API_URL}/v1/analyses`, () =>
        problem(429, 'quota_exceeded', {}, header === undefined ? {} : { 'Retry-After': header }),
      ),
    )
    const error = (await makeClient()
      .analyzeMessage({ kind: 'sms', content: 'Hi' })
      .catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('quota_exceeded')
    expect(error.retryAfterSeconds).toBeNull()
  })

  it('treats a gateway 429 as throttling, not as the daily quota', async () => {
    server.use(http.post(`${API_URL}/v1/scenarios`, () => gatewayError(429, 'Too Many Requests')))
    const error = (await makeClient().generateScenario('email').catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(429)
    expect(error.code).toBeNull()
    expect(error.gateway).toEqual({ message: 'Too Many Requests' })
    expect(error.retryAfterSeconds).toBeNull()
  })

  it.each([
    ['an unknown code', { type: 'urn:phishai:problem:teapot', title: 'Teapot', status: 418, code: 'teapot' }],
    ['no code', { type: 'about:blank', title: 'Bad', status: 418 }],
    ['a type that does not match the code', { type: 'about:blank', title: 'Bad', status: 418, code: 'conflict' }],
    ['a status that differs from the response', { type: 'urn:phishai:problem:conflict', title: 'Bad', status: 409, code: 'conflict' }],
  ])('does not trust a problem body with %s', async (_, body) => {
    server.use(
      http.get(`${API_URL}/v1/me/progress`, () =>
        HttpResponse.json(body, { status: 418, headers: { 'Content-Type': 'application/problem+json' } }),
      ),
    )
    const error = (await makeClient().getProgress().catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(418)
    // Never a contract error: ProblemCode is open (x-open-enum), and every build since
    // 1.6.0 reads a code it does not know this way (docs/architecture.md).
    expect(error).not.toBeInstanceOf(ContractError)
    expect(error.problem).toBeNull()
    expect(error.code).toBeNull()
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

  it('rejects a scenario that breaks the contract, such as one from an API older than the site', async () => {
    // Contract 1.4.0 added organization; an API rolled back to 1.3 sends scenarios without it.
    const older = { ...emailScenario, organization: undefined }
    server.use(http.get(`${API_URL}/v1/demo/scenarios`, () => HttpResponse.json({ scenarios: [older] })))
    const error = (await makeClient().listDemoScenarios('email').catch((e: unknown) => e)) as ContractError
    expect(error).toBeInstanceOf(ContractError)
    expect(error).toBeInstanceOf(ApiError)
    expect(error.violation).toBe('$.scenarios[0].organization is missing')
  })

  it('checks every success response, not only scenarios', async () => {
    server.use(
      http.post(`${API_URL}/v1/scenarios`, () => HttpResponse.json({ ...emailScenario, type: 'sms' }, { status: 201 })),
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, () => HttpResponse.json({ ...phishingResult, redFlags: [{ category: 'lookalike_domain' }] })),
      http.get(`${API_URL}/v1/me/progress`, () => HttpResponse.json({ ...progress, totalAttempts: '23' })),
      http.post(`${API_URL}/v1/analyses`, () => HttpResponse.json({ ...analysis, verdict: 'probably' })),
      http.post(`${API_URL}/v1/scenarios/:id/audio`, () => HttpResponse.json({ url: 'https://audio.phishai.test/a.mp3' })),
    )
    const client = makeClient()
    const failures = await Promise.all([
      client.generateScenario('email').catch((e: unknown) => e),
      client.submitDemoAttempt('demo-email-0001', 'phishing').catch((e: unknown) => e),
      client.getProgress().catch((e: unknown) => e),
      client.analyzeMessage({ kind: 'url', content: 'https://example.com' }).catch((e: unknown) => e),
      client.createScenarioAudio('gen-voice-0001').catch((e: unknown) => e),
    ])
    expect(failures.map((failure) => (failure as ContractError).violation)).toEqual([
      '$.type is not one of email, voice, web',
      '$.redFlags[0].evidence is missing',
      '$.totalAttempts is string, not integer',
      '$.verdict is not one of likely_phishing, suspicious, likely_legitimate',
      '$.expiresInSeconds is missing',
    ])
  })

  it('accepts a field the site does not know yet, as from an API newer than the site', async () => {
    const newer = { ...emailScenario, organization: { ...emailScenario.organization, tagline: 'new in a later contract' }, rating: 4 }
    server.use(http.get(`${API_URL}/v1/demo/scenarios`, () => HttpResponse.json({ scenarios: [newer] })))
    await expect(makeClient().listDemoScenarios('email')).resolves.toEqual([newer])
  })

  it('rejects a body that is not valid JSON', async () => {
    server.use(http.get(`${API_URL}/v1/me/progress`, () => new HttpResponse('{"totalAttempts":', { status: 200, headers: { 'Content-Type': 'application/json' } })))
    const error = (await makeClient().getProgress().catch((e: unknown) => e)) as ContractError
    expect(error).toBeInstanceOf(ContractError)
    expect(error.violation).toBe('the body is not valid JSON')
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
