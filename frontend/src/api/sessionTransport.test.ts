// The one rule of the signed in transport (client.ts), over every signed in operation and every
// await on its way: a request is sent only if, right before it goes, the session it began under
// is still this page's session and the token about to be attached belongs to that session's
// user. Every tab shares one token store, so the token can belong to someone else before this
// page has noticed (another tab signed in), or after it has (a token lookup that started earlier).
import { HttpResponse, http } from 'msw/http'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { AuthError } from '../auth/errors.ts'
import { FIRST_PLANNED, ROUND_ID, roundWith } from '../test/progression.ts'
import { API_URL } from '../test/fixtures.ts'
import { TEST_USER_ID, callerOf, gatewayError, server, testAccessToken } from '../test/server.ts'
import { ApiError, SessionChangedError, createApiClient, type ApiCalls } from './client.ts'
import { START_REFUSALS } from '../features/round/roundState.ts'
import { provesNothingRecorded } from './outcome.ts'

type Session = { readonly userId: string }
const BOB_ID = 'sub-bob'

/** What every tab shares: whose token a lookup returns now (or that the session is over). */
type Store = { kind: 'user'; userId: string; version: number } | { kind: 'signed-out' } | { kind: 'expired' }

const OPERATIONS: readonly [string, (api: ApiCalls) => Promise<unknown>][] = [
  ['start a round', (api) => api.startRound(ROUND_ID, 'UTC')],
  ['the read before a start', (api) => api.getCurrentRound()],
  ['complete a round', (api) => api.completeRound(ROUND_ID)],
  ['answer a round item', (api) => api.answerRoundItem(ROUND_ID, FIRST_PLANNED.scenario.id, 'phishing')],
  ['answer a review', (api) => api.answerReviewItem('pool-voice-0009', 'phishing')],
  ['analyze a message', (api) => api.analyzeMessage({ kind: 'email', content: 'Hello' })],
  ['fetch call audio', (api) => api.createPoolItemAudio('pool-voice-0001')],
  ['fill the pool', (api) => api.addPracticePoolItem()],
  ['read progression', (api) => api.getProgression()],
  ['read reviews', (api) => api.listReviewItems()],
]

/** Where the change happens: before the call, while its token is looked up (the lookup answering with the token as it was when it began, or as it is when it ends), while the request is out, or while its body is read. */
const POINTS = ['before entry', 'token lookup (stale answer)', 'token lookup (fresh answer)', 'during fetch', 'during parsing'] as const
type Point = (typeof POINTS)[number]

/**
 * What changes. `detected`: this page applied it (its session object changed). An account
 * switch not yet detected changes only the shared store, as another tab's sign in does.
 */
const EVENTS = ['account switch detected', 'account switch not yet detected', 'sign out', 'sign out then same account', 'expiry', 'ordinary refresh'] as const
type Event = (typeof EVENTS)[number]

function tokenOf(store: Store): Promise<string> {
  if (store.kind === 'user') return Promise.resolve(testAccessToken(store.userId, store.version))
  return Promise.reject(new AuthError('signed-out', 'Your session has ended. Sign in again.'))
}

function setup(event: Event, point: Point) {
  const dana: Session = { userId: TEST_USER_ID }
  const env: { current: Session | null; store: Store } = { current: dana, store: { kind: 'user', userId: TEST_USER_ID, version: 1 } }
  const apply = () => {
    switch (event) {
      case 'account switch detected':
        env.store = { kind: 'user', userId: BOB_ID, version: 1 }
        env.current = { userId: BOB_ID }
        break
      case 'account switch not yet detected':
        env.store = { kind: 'user', userId: BOB_ID, version: 1 }
        break
      case 'sign out':
        env.store = { kind: 'signed-out' }
        env.current = null
        break
      case 'sign out then same account':
        env.store = { kind: 'user', userId: TEST_USER_ID, version: 2 }
        env.current = { userId: TEST_USER_ID }
        break
      case 'expiry':
        env.store = { kind: 'expired' }
        break
      case 'ordinary refresh':
        env.store = { kind: 'user', userId: TEST_USER_ID, version: 2 }
        break
    }
  }

  /** Every request that left the client: whose token it carried, and whether the page's session was still the one it began under. */
  const sent: { caller: string | null; underItsSession: boolean; token: string }[] = []
  const realFetch = globalThis.fetch
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init)
    sent.push({ caller: callerOf(request), underItsSession: env.current === dana, token: request.headers.get('Authorization') ?? '' })
    if (point === 'during fetch') {
      apply()
      // An access token that expired on its way is refused by the API Gateway authorizer.
      if (event === 'expiry') return new Response(JSON.stringify({ message: 'Unauthorized' }), { status: 401, headers: { 'Content-Type': 'application/json' } })
    }
    const response = await realFetch(request)
    if (point === 'during parsing') {
      const json: () => Promise<unknown> = response.json.bind(response)
      response.json = async (): Promise<unknown> => {
        apply()
        await Promise.resolve()
        return json()
      }
    }
    return response
  })

  const onUnauthorized = vi.fn(() => {
    // As AuthProvider.expireSession: the session ends here.
    env.current = null
  })
  const onAccountMismatch = vi.fn()
  const client = createApiClient({
    baseUrl: API_URL,
    getAccessToken: () => {
      const atStart = env.store
      if (point.startsWith('token lookup')) {
        return new Promise<string>((resolve, reject) => {
          setTimeout(() => {
            apply()
            tokenOf(point === 'token lookup (stale answer)' ? atStart : env.store).then(resolve, reject)
          }, 0)
        })
      }
      return tokenOf(env.store)
    },
    currentSession: () => env.current,
    onUnauthorized,
    onAccountMismatch,
  })
  return { env, dana, sent, client, apply, onUnauthorized, onAccountMismatch }
}

const SETTLES_WITHIN_MS = 2000

const CASES = OPERATIONS.flatMap(([operation, call]) => POINTS.flatMap((point) => EVENTS.map((event) => ({ operation, call, point, event }))))

describe('the signed in transport, over every operation, await point and session change', () => {
  beforeEach(() => {
    // An open round, so the read before a start answers with a body like every other operation.
    server.use(http.get(`${API_URL}/v1/rounds/current`, ({ request }) => (callerOf(request) === TEST_USER_ID ? HttpResponse.json(roundWith()) : gatewayError(401, 'Unauthorized'))))
  })

  it('covers the whole matrix', () => {
    expect(CASES).toHaveLength(OPERATIONS.length * POINTS.length * EVENTS.length)
  })

  it.each(CASES)('$operation · $point · $event', async ({ call, point, event }) => {
    const t = setup(event, point)
    try {
      if (point === 'before entry') t.apply()
      const bound = t.client.bindTo(t.dana)
      const outcome = await Promise.race([
        call(bound).then(
          (value) => ({ settled: 'resolved' as const, value }),
          (error: unknown) => ({ settled: 'rejected' as const, error }),
        ),
        new Promise<{ settled: 'hung' }>((resolve) =>
          setTimeout(() => {
            resolve({ settled: 'hung' })
          }, SETTLES_WITHIN_MS),
        ),
      ])

      // No action is left spinning.
      expect(outcome.settled).not.toBe('hung')
      // Nothing ever leaves with a token for anyone but the session's user, or once that session ended.
      for (const request of t.sent) {
        expect(request.caller).toBe(TEST_USER_ID)
        expect(request.underItsSession).toBe(true)
      }
      // Only a real expiry ends the session; a token of another account is never taken for one.
      if (event !== 'expiry') expect(t.onUnauthorized).not.toHaveBeenCalled()
      expect(t.onUnauthorized.mock.calls.length).toBeLessThanOrEqual(1)
      if (event !== 'account switch not yet detected') expect(t.onAccountMismatch).not.toHaveBeenCalled()

      if (outcome.settled === 'resolved') {
        // A result is returned only to the session that is still current: late ones are dropped.
        expect(t.env.current).toBe(t.dana)
        expect(outcome.value).toBeDefined()
      } else if (outcome.settled === 'rejected') {
        // Errors surface as errors, and none of them proves nothing was recorded, so retry-safe ids survive.
        expect(outcome.error).toBeInstanceOf(Error)
        expect(provesNothingRecorded(outcome.error, START_REFUSALS)).toBe(false)
        if (t.env.current !== t.dana) expect(outcome.error).toBeInstanceOf(SessionChangedError)
      }

      const tokenLookupSawIt = point === 'before entry' || point === 'token lookup (fresh answer)'
      switch (event) {
        case 'ordinary refresh':
          // The same user's new token: the call goes through, at every await point.
          expect(outcome.settled).toBe('resolved')
          expect(t.sent).toHaveLength(1)
          if (tokenLookupSawIt) expect(t.sent[0]?.token).toBe(`Bearer ${testAccessToken(TEST_USER_ID, 2)}`)
          break
        case 'account switch not yet detected':
          if (tokenLookupSawIt) {
            // The lookup returned the other account's token: nothing is sent, and the page is told to read the session again.
            expect(t.sent).toEqual([])
            expect(outcome.settled).toBe('rejected')
            expect(t.onAccountMismatch).toHaveBeenCalledOnce()
          } else {
            expect(t.onAccountMismatch).not.toHaveBeenCalled()
          }
          break
        case 'account switch detected':
        case 'sign out':
        case 'sign out then same account':
          expect(outcome.settled).toBe('rejected')
          if (point !== 'during fetch' && point !== 'during parsing') expect(t.sent).toEqual([])
          break
        case 'expiry':
          if (point === 'during fetch' || tokenLookupSawIt) {
            expect(t.onUnauthorized).toHaveBeenCalledOnce()
            expect(outcome.settled).toBe('rejected')
          }
          if (tokenLookupSawIt) expect(t.sent).toEqual([])
          break
      }
    } finally {
      vi.unstubAllGlobals()
    }
  })
})

describe('the subject check', () => {
  function clientWith(token: string, current: Session | null) {
    const onUnauthorized = vi.fn()
    const onAccountMismatch = vi.fn()
    const fetchSpy = vi.fn(globalThis.fetch)
    vi.stubGlobal('fetch', fetchSpy)
    const client = createApiClient({ baseUrl: API_URL, getAccessToken: () => Promise.resolve(token), currentSession: () => current, onUnauthorized, onAccountMismatch })
    return { client, onUnauthorized, onAccountMismatch, fetchSpy }
  }

  it('sends nothing with a token whose subject cannot be read, and says so as an error, not as a changed session', async () => {
    const session = { userId: TEST_USER_ID }
    for (const token of ['not-a-jwt', 'a.!!!.b', `${btoa('{}')}.${btoa('{"sub":42}')}.s`]) {
      const t = clientWith(token, session)
      const error = await t.client.bindTo(session).getProgression().catch((e: unknown) => e)
      expect(error).toBeInstanceOf(AuthError)
      expect(error).not.toBeInstanceOf(SessionChangedError)
      expect(t.fetchSpy).not.toHaveBeenCalled()
      expect(t.onUnauthorized).not.toHaveBeenCalled()
      expect(t.onAccountMismatch).not.toHaveBeenCalled()
      vi.unstubAllGlobals()
    }
  })

  it('sends no signed in call, nor looks up a token, for a page with no session', async () => {
    const getAccessToken = vi.fn(() => Promise.resolve(testAccessToken(BOB_ID)))
    const fetchSpy = vi.fn(globalThis.fetch)
    vi.stubGlobal('fetch', fetchSpy)
    const client = createApiClient({ baseUrl: API_URL, getAccessToken, currentSession: () => null, onUnauthorized: vi.fn(), onAccountMismatch: vi.fn() })
    await expect(client.bindTo(null).getProgression()).rejects.toMatchObject({ code: 'signed-out' })
    await expect(client.getProgression()).rejects.toMatchObject({ code: 'signed-out' })
    expect(getAccessToken).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
  })

  it('leaves the public demo alone: no token, no session needed, whatever the store holds', async () => {
    const t = clientWith(testAccessToken(BOB_ID), { userId: TEST_USER_ID })
    await expect(t.client.bindTo(null).listDemoScenarios('email')).resolves.toHaveLength(5)
    await expect(t.client.listDemoScenarios('email')).resolves.toHaveLength(5)
    expect(new Headers(t.fetchSpy.mock.calls[0]?.[1]?.headers).get('Authorization')).toBeNull()
    expect(t.onAccountMismatch).not.toHaveBeenCalled()
    vi.unstubAllGlobals()
  })

  it('checks the unbound client the same way, against the session current when the call began', async () => {
    const t = clientWith(testAccessToken(BOB_ID), { userId: TEST_USER_ID })
    await expect(t.client.getProgression()).rejects.toBeInstanceOf(SessionChangedError)
    expect(t.fetchSpy).not.toHaveBeenCalled()
    expect(t.onAccountMismatch).toHaveBeenCalledOnce()
    vi.unstubAllGlobals()
  })

  it('still reports a 401 for the session that sent it', async () => {
    const session = { userId: TEST_USER_ID }
    const t = clientWith(testAccessToken(TEST_USER_ID), session)
    vi.unstubAllGlobals()
    vi.stubGlobal('fetch', () => Promise.resolve(new Response(JSON.stringify({ message: 'Unauthorized' }), { status: 401, headers: { 'Content-Type': 'application/json' } })))
    const error = await t.client.bindTo(session).getProgression().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(t.onUnauthorized).toHaveBeenCalledOnce()
    vi.unstubAllGlobals()
  })
})
