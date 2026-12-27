import { HttpResponse, http } from 'msw/http'
import { describe, expect, it, vi } from 'vitest'
import {
  API_URL,
  BUSY_RETRY_AFTER_SECONDS,
  QUOTA_RETRY_AFTER_SECONDS,
  analysis,
  demoScenarios,
  emailScenario,
  analysisWithXp,
  phishingResult,
  problemBody,
  scenarioAudio,
} from '../test/fixtures.ts'
import { FIRST_PLANNED, ROUND_ID, gradedAnswer, preparingPractice, regularLearner, reviewItems, reviewResult, roundWith, summaryOf } from '../test/progression.ts'
import { TEST_ACCESS_TOKEN, TEST_USER_ID, gatewayError, problem, quotaExceeded, server } from '../test/server.ts'
import { AuthError } from '../auth/errors.ts'
import { ApiError, ContractError, NetworkError, SessionChangedError, createApiClient } from './client.ts'

/** The test account's session; the default token (TEST_ACCESS_TOKEN) is its user's. */
const DANA = { userId: TEST_USER_ID }

function makeClient(overrides: Partial<Parameters<typeof createApiClient>[0]> = {}) {
  return createApiClient({
    baseUrl: API_URL,
    getAccessToken: () => Promise.resolve(TEST_ACCESS_TOKEN),
    onUnauthorized: vi.fn(),
    onAccountMismatch: vi.fn(),
    currentSession: () => DANA,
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
  it('starts a round with the bearer token, sending the round id and time zone it chose', async () => {
    let sent: unknown = null
    server.use(
      http.post(`${API_URL}/v1/rounds`, async ({ request }) => {
        sent = await request.json()
        return HttpResponse.json({ round: roundWith() }, { status: 201 })
      }),
    )
    await expect(makeClient().startRound(ROUND_ID, 'Europe/Paris')).resolves.toEqual({ round: roundWith() })
    expect(sent).toEqual({ roundId: ROUND_ID, timeZone: 'Europe/Paris' })
  })

  it('plays a round, reads progression and reviews, fills the pool, fetches audio and analyzes a message', async () => {
    const client = makeClient()
    await expect(client.answerRoundItem(ROUND_ID, FIRST_PLANNED.scenario.id, 'phishing')).resolves.toEqual(gradedAnswer(FIRST_PLANNED, 'phishing', regularLearner.totalXp))
    await expect(client.completeRound(ROUND_ID)).resolves.toEqual(summaryOf({ xpBefore: regularLearner.totalXp }))
    await expect(client.getProgression()).resolves.toEqual(regularLearner)
    await expect(client.listReviewItems()).resolves.toEqual(reviewItems)
    await expect(client.answerReviewItem('pool-voice-0009', 'phishing')).resolves.toEqual(reviewResult('call', 'phishing'))
    await expect(client.addPracticePoolItem()).resolves.toEqual({ itemsNeeded: 0 })
    await expect(client.createPoolItemAudio('pool-voice-0001')).resolves.toEqual(scenarioAudio)
    await expect(client.analyzeMessage({ kind: 'email', content: 'Hello' })).resolves.toEqual(analysisWithXp)
  })

  it('reads no open round as a 404 problem', async () => {
    const error = (await makeClient().getCurrentRound().catch((e: unknown) => e)) as ApiError
    expect(error.status).toBe(404)
    expect(error.code).toBe('not_found')
  })

  it('creates pool audio and fills the pool with POST and no body', async () => {
    const seen: { method: string; body: string; auth: string | null }[] = []
    server.use(
      http.all(`${API_URL}/v1/practice-pool/items/:id/audio`, async ({ request }) => {
        seen.push({ method: request.method, body: await request.text(), auth: request.headers.get('Authorization') })
        return HttpResponse.json(scenarioAudio)
      }),
      http.all(`${API_URL}/v1/practice-pool/items`, async ({ request }) => {
        seen.push({ method: request.method, body: await request.text(), auth: request.headers.get('Authorization') })
        return HttpResponse.json({ itemsNeeded: 1 }, { status: 201 })
      }),
    )
    await makeClient().createPoolItemAudio('pool-voice-0001')
    await makeClient().addPracticePoolItem()
    expect(seen).toEqual([
      { method: 'POST', body: '', auth: `Bearer ${TEST_ACCESS_TOKEN}` },
      { method: 'POST', body: '', auth: `Bearer ${TEST_ACCESS_TOKEN}` },
    ])
  })

  it('refuses round and item ids that do not match the contract pattern', async () => {
    await expect(makeClient().answerRoundItem('../me', 'pool-email-0001', 'phishing')).rejects.toThrow('Round id does not match the API contract.')
    await expect(makeClient().answerRoundItem(ROUND_ID, 'x/y', 'phishing')).rejects.toThrow('Item id does not match the API contract.')
    await expect(makeClient().startRound('UPPER-CASE-ID', 'UTC')).rejects.toThrow('Round id does not match the API contract.')
  })

  it('reads the practice member of pool_exhausted, and distrusts a problem whose practice breaks the contract', async () => {
    server.use(http.post(`${API_URL}/v1/rounds`, () => problem(409, 'pool_exhausted', { practice: preparingPractice })))
    const error = (await makeClient().startRound(ROUND_ID, 'UTC').catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('pool_exhausted')
    expect(error.practice).toEqual(preparingPractice)

    server.use(
      http.post(`${API_URL}/v1/rounds`, () =>
        HttpResponse.json({ ...problemBody(409, 'pool_exhausted'), practice: { status: 'soon' } }, { status: 409, headers: { 'Content-Type': 'application/problem+json' } }),
      ),
    )
    const broken = (await makeClient().startRound(ROUND_ID, 'UTC').catch((e: unknown) => e)) as ApiError
    expect(broken.status).toBe(409)
    expect(broken.problem).toBeNull()
    expect(broken.practice).toBeNull()
  })

  it('fails without calling the API when there is no session', async () => {
    const getAccessToken = () => Promise.reject(new Error('No session'))
    const spy = vi.fn()
    server.events.on('request:start', spy)
    await expect(makeClient({ getAccessToken }).getProgression()).rejects.toThrow('No session')
    server.events.removeAllListeners()
    expect(spy).not.toHaveBeenCalled()
  })

  it('ends the session when the token cannot be read because the session is over', async () => {
    const onUnauthorized = vi.fn()
    const getAccessToken = () => Promise.reject(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
    const spy = vi.fn()
    server.events.on('request:start', spy)
    await expect(makeClient({ getAccessToken, onUnauthorized }).getProgression()).rejects.toMatchObject({ code: 'signed-out' })
    server.events.removeAllListeners()
    expect(spy).not.toHaveBeenCalled()
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('keeps the session when the token cannot be read for a transient reason', async () => {
    const onUnauthorized = vi.fn()
    const getAccessToken = () => Promise.reject(new AuthError('network', 'Could not reach the sign in service.'))
    await expect(makeClient({ getAccessToken, onUnauthorized }).getProgression()).rejects.toMatchObject({ code: 'network' })
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('reports a gateway 401 to onUnauthorized and keeps its message', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progression`, () => gatewayError(401, 'Unauthorized')))
    const error = (await makeClient({ onUnauthorized }).getProgression().catch((e: unknown) => e)) as ApiError
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(401)
    expect(error.problem).toBeNull()
    expect(error.code).toBeNull()
    expect(error.gateway).toEqual({ message: 'Unauthorized' })
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })

  it('also treats an application 401 (unauthenticated problem) as an ended session', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progression`, () => problem(401, 'unauthenticated')))
    const error = (await makeClient({ onUnauthorized }).getProgression().catch((e: unknown) => e)) as ApiError
    expect(error.code).toBe('unauthenticated')
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

describe('a response that belongs to a previous session', () => {
  it('does not end the current session when a delayed 401 comes from the session that sent it', async () => {
    const onUnauthorized = vi.fn()
    let current = DANA
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => {
        current = { userId: 'user-b' } // the account changes while the request is in flight
        return gatewayError(401, 'Unauthorized')
      }),
    )
    const error = (await makeClient({ onUnauthorized, currentSession: () => current }).getProgression().catch((e: unknown) => e)) as SessionChangedError
    // Dropped as the earlier session's: the 401 is only its cause.
    expect(error).toBeInstanceOf(SessionChangedError)
    expect((error.cause as ApiError).status).toBe(401)
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('does not end the current session when the old session fails to read its token after the account changed', async () => {
    const onUnauthorized = vi.fn()
    let current = DANA
    const getAccessToken = () => {
      current = { userId: 'user-b' }
      return Promise.reject(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
    }
    const error = await makeClient({ getAccessToken, onUnauthorized, currentSession: () => current }).getProgression().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(SessionChangedError)
    expect((error as Error).cause).toMatchObject({ code: 'signed-out' })
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  // Sessions are compared by identity: the same account signed out and back in is another session.
  it.each([
    ['the same account signed out and back in', (a: { userId: string }) => [null, { userId: a.userId }]],
    ['another account, then the first one again', (a: { userId: string }) => [{ userId: 'user-b' }, { userId: a.userId }]],
  ])('drops a success that arrives after %s, before anyone can write it', async (_, later) => {
    const first = { userId: TEST_USER_ID }
    let current: { userId: string } | null = first
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => {
        for (const next of later(first)) current = next
        return HttpResponse.json(regularLearner)
      }),
    )
    await expect(makeClient({ currentSession: () => current }).getProgression()).rejects.toBeInstanceOf(SessionChangedError)
  })

  it('drops a 401 of a session that ended and came back as the same account, without ending the new one', async () => {
    const onUnauthorized = vi.fn()
    let current = { userId: TEST_USER_ID }
    server.use(
      http.get(`${API_URL}/v1/me/progression`, () => {
        current = { userId: TEST_USER_ID }
        return gatewayError(401, 'Unauthorized')
      }),
    )
    await expect(makeClient({ onUnauthorized, currentSession: () => current }).getProgression()).rejects.toBeInstanceOf(SessionChangedError)
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('answers public calls whatever the session does meanwhile', async () => {
    let current: { userId: string } | null = DANA
    server.use(
      http.get(`${API_URL}/v1/demo/scenarios`, () => {
        current = null
        return HttpResponse.json({ scenarios: [] })
      }),
    )
    await expect(makeClient({ currentSession: () => current }).listDemoScenarios('email')).resolves.toEqual([])
  })

  it('still ends the session when the 401 answers a request sent under the current one', async () => {
    const onUnauthorized = vi.fn()
    server.use(http.get(`${API_URL}/v1/me/progression`, () => gatewayError(401, 'Unauthorized')))
    const session = { userId: TEST_USER_ID }
    await makeClient({ onUnauthorized, currentSession: () => session }).getProgression().catch(() => undefined)
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

// The waitlist is public: it follows #20's transport rule for public calls (no session is
// needed, no token is ever taken, and its answer never ends a session), under the session
// current when it starts, a bound one, or none at all.
describe('the public waitlist call', () => {
  const JOIN = { email: 'dana@example.com', consentVersion: '2026-11-25' } as const

  function captureJoin(answer: () => Response = () => HttpResponse.json({ status: 'received' }, { status: 202 })) {
    const seen: (string | null)[] = []
    server.use(
      http.post(`${API_URL}/v1/waitlist`, ({ request }) => {
        seen.push(request.headers.get('Authorization'))
        return answer()
      }),
    )
    return seen
  }

  it.each([
    ['signed in', () => DANA],
    ['signed out', () => null],
  ])('takes no token while %s', async (_, currentSession) => {
    const getAccessToken = vi.fn(() => Promise.resolve(TEST_ACCESS_TOKEN))
    const seen = captureJoin()
    await expect(makeClient({ getAccessToken, currentSession }).joinWaitlist(JOIN)).resolves.toEqual({ status: 'received' })
    expect(seen).toEqual([null])
    expect(getAccessToken).not.toHaveBeenCalled()
  })

  it('is sent when bound to no session, and when bound to one that has ended', async () => {
    const seen = captureJoin()
    const client = makeClient({ currentSession: () => null })
    await client.bindTo(null).joinWaitlist(JOIN)
    await client.bindTo(DANA).joinWaitlist(JOIN)
    expect(seen).toEqual([null, null])
  })

  it('never ends a session, whatever it is answered', async () => {
    const onUnauthorized = vi.fn()
    captureJoin(() => gatewayError(401, 'Unauthorized'))
    await expect(makeClient({ onUnauthorized }).joinWaitlist(JOIN)).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).not.toHaveBeenCalled()
  })

  it('answers whatever the session does meanwhile', async () => {
    let current: { userId: string } | null = DANA
    captureJoin(() => {
      current = { userId: 'user-b' }
      return HttpResponse.json({ status: 'received' }, { status: 202 })
    })
    await expect(makeClient({ currentSession: () => current }).joinWaitlist(JOIN)).resolves.toEqual({ status: 'received' })
  })
})

describe('errors', () => {
  it('parses RFC 9457 problem details with their code', async () => {
    server.use(
      http.post(`${API_URL}/v1/practice-pool/items`, () =>
        problem(422, 'content_blocked', { detail: 'The request was blocked.', requestId: 'req-7f3a' }),
      ),
    )
    const error = (await makeClient().addPracticePoolItem().catch((e: unknown) => e)) as ApiError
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
    ['an unknown scope', { kind: 'model', scope: 'company' }],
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
      http.post(`${API_URL}/v1/rounds/:roundId/items/:itemId/answer`, () =>
        problem(503, 'service_unavailable', { requestId: 'req-busy' }, { 'Retry-After': String(BUSY_RETRY_AFTER_SECONDS) }),
      ),
    )
    const error = (await makeClient()
      .answerRoundItem(ROUND_ID, 'pool-email-0001', 'phishing')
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
    server.use(http.post(`${API_URL}/v1/practice-pool/items`, () => gatewayError(429, 'Too Many Requests')))
    const error = (await makeClient().addPracticePoolItem().catch((e: unknown) => e)) as ApiError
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
      http.get(`${API_URL}/v1/me/progression`, () =>
        HttpResponse.json(body, { status: 418, headers: { 'Content-Type': 'application/problem+json' } }),
      ),
    )
    const error = (await makeClient().getProgression().catch((e: unknown) => e)) as ApiError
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
    server.use(http.get(`${API_URL}/v1/me/progression`, () => new HttpResponse('<html></html>', { status: 200 })))
    const error = (await makeClient().getProgression().catch((e: unknown) => e)) as ApiError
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
      http.post(`${API_URL}/v1/rounds`, () => HttpResponse.json({ round: { ...roundWith(), items: [{ scenario: { ...emailScenario, type: 'sms' } }] } }, { status: 201 })),
      http.post(`${API_URL}/v1/demo/scenarios/:id/attempts`, () => HttpResponse.json({ ...phishingResult, redFlags: [{ category: 'lookalike_domain' }] })),
      http.get(`${API_URL}/v1/me/progression`, () => HttpResponse.json({ ...regularLearner, totalXp: '23' })),
      http.post(`${API_URL}/v1/analyses`, () => HttpResponse.json({ ...analysis, verdict: 'probably' })),
      http.post(`${API_URL}/v1/practice-pool/items/:id/audio`, () => HttpResponse.json({ url: 'https://audio.phishai.test/a.mp3' })),
    )
    const client = makeClient()
    const failures = await Promise.all([
      client.startRound(ROUND_ID, 'UTC').catch((e: unknown) => e),
      client.submitDemoAttempt('demo-email-0001', 'phishing').catch((e: unknown) => e),
      client.getProgression().catch((e: unknown) => e),
      client.analyzeMessage({ kind: 'url', content: 'https://example.com' }).catch((e: unknown) => e),
      client.createPoolItemAudio('pool-voice-0001').catch((e: unknown) => e),
    ])
    expect(failures.map((failure) => (failure as ContractError).violation)).toEqual([
      '$.round.items[0].scenario.type is not one of email, voice, web',
      '$.redFlags[0].evidence is missing',
      '$.totalXp is string, not integer',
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
    server.use(http.get(`${API_URL}/v1/me/progression`, () => new HttpResponse('{"totalXp":', { status: 200, headers: { 'Content-Type': 'application/json' } })))
    const error = (await makeClient().getProgression().catch((e: unknown) => e)) as ContractError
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
