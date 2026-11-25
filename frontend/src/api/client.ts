// A small fetch client whose paths, parameters, bodies and responses are all
// typed from the generated contract in ./schema.d.ts, and whose success responses are
// checked against that contract at run time (./contract.ts) before anything reads them.
import { responseViolation, violation } from './contract.ts'
import type { paths } from './schema.d.ts'
import type { AnalysisRequest, GatewayError, Practice, Problem, ProblemCode, ProblemQuota, ScenarioType, Verdict } from './types.ts'
import { isProblemCode, isQuotaKind, isQuotaScope, problemType } from './types.ts'
import { isSessionEnded } from '../auth/errors.ts'

type Method = 'get' | 'post'
type PathsWith<M extends Method> = { [P in keyof paths]: paths[P][M] extends object ? P : never }[keyof paths]
type Operation<P extends keyof paths, M extends Method> = NonNullable<paths[P][M]>

type JsonOf<R> = R extends { content: { 'application/json': infer B } } ? B : never
type SuccessBody<O> = O extends { responses: infer R }
  ? { [S in keyof R]: S extends 200 | 201 ? JsonOf<R[S]> : never }[keyof R]
  : never
type RequestBody<O> = O extends { requestBody: { content: { 'application/json': infer B } } } ? B : never
type PathParams<O> = O extends { parameters: { path: infer P } } ? P : never
type QueryParams<O> = O extends { parameters: { query: infer Q } } ? Q : never

type RequestOptions<O> = { auth: boolean } & ([PathParams<O>] extends [never] ? unknown : { path: PathParams<O> }) &
  ([QueryParams<O>] extends [never] ? unknown : { query: QueryParams<O> }) &
  ([RequestBody<O>] extends [never] ? unknown : { body: RequestBody<O> })

const SCENARIO_ID = /^[a-z0-9-]{8,64}$/
const ROUND_ID = SCENARIO_ID
/** Stands for a body that failed to parse, which no JSON value can equal. */
const INVALID_JSON = Symbol('invalid JSON')
const DEFAULT_TIMEOUT_MS = 30_000
const DELTA_SECONDS = /^\d+$/

type ErrorDetails = {
  problem?: Problem | null
  gateway?: GatewayError | null
  retryAfterSeconds?: number | null
  receivedAt?: Date
  message?: string
}

/**
 * A response outside 2xx. The contract says to branch on `status`: the
 * application answers with problem details (`problem`, with a `code`), while
 * API Gateway answers some 401, 429 and 5xx responses itself (`gateway`).
 */
export class ApiError extends Error {
  override name = 'ApiError'
  readonly status: number
  readonly problem: Problem | null
  readonly gateway: GatewayError | null
  /**
   * Seconds to wait before retrying, from Retry-After on the problems that carry it:
   * `quota_exceeded` (until the daily quota resets) and `service_unavailable`.
   */
  readonly retryAfterSeconds: number | null
  readonly receivedAt: Date

  constructor(status: number, details: ErrorDetails = {}) {
    const { problem = null, gateway = null, retryAfterSeconds = null, receivedAt = new Date(), message } = details
    super(message ?? problem?.title ?? gateway?.message ?? `The API responded with status ${status}.`)
    this.status = status
    this.problem = problem
    this.gateway = gateway
    this.retryAfterSeconds = retryAfterSeconds
    this.receivedAt = receivedAt
  }

  get code(): ProblemCode | null {
    return this.problem?.code ?? null
  }

  get requestId(): string | undefined {
    return this.problem?.requestId
  }

  /** Which daily limit refused the call, on `quota_exceeded`. */
  get quota(): ProblemQuota | null {
    return this.problem?.quota ?? null
  }

  /** Whether the learner can start a round, on `pool_exhausted` and `out_of_practice`. */
  get practice(): Practice | null {
    return this.problem?.practice ?? null
  }
}

/**
 * A success response whose body breaks the contract: not JSON, or a shape the site cannot
 * render, such as a scenario without its organization from an API older than the site
 * (during a rollback, docs/architecture.md). Nothing reads the body; every screen shows
 * its "try again" state (errorMessage.ts).
 */
export class ContractError extends ApiError {
  override name = 'ContractError'
  /** Where the body breaks the contract, for the console; never shown to the visitor. */
  readonly violation: string

  constructor(status: number, violation: string) {
    super(status, { message: `The API response does not match the contract: ${violation}.` })
    this.violation = violation
  }
}

export class NetworkError extends Error {
  override name = 'NetworkError'
}

/**
 * A signed in call whose session ended while it was on its way (a sign out, another account,
 * or signing out and back in as the same one). Whatever it brought back belongs to the
 * earlier session, so it is dropped here, before any caller can write it anywhere. What the
 * server did with the request is unknown to the caller.
 */
export class SessionChangedError extends Error {
  override name = 'SessionChangedError'
}

export type ApiClientOptions = {
  baseUrl: string
  /**
   * Resolves the current Cognito access token. Rejects with an AuthError whose
   * code is 'signed-out' when the session is over, or another code when the
   * failure is transient.
   */
  getAccessToken: () => Promise<string>
  /**
   * The signed in session right now, or null. Compared by identity: read when
   * a signed in request starts and again when it ends, so neither its result
   * nor its failure (a 401 ending the session) is applied to a later session,
   * even one of the same account.
   */
  currentSession: () => unknown
  /**
   * Called when the session is over: a signed in call got 401, or the token
   * could not be read. Only called when the session that sent the request is
   * still the current one.
   */
  onUnauthorized: () => void
  timeoutMs?: number
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/** A problem's `practice` member, checked against the contract like a success body. */
function asPractice(value: unknown): Practice | null {
  return violation({ $ref: 'Practice' }, value) === null ? (value as Practice) : null
}

function asQuota(value: unknown): ProblemQuota | null {
  if (!isRecord(value)) return null
  const { kind, scope } = value
  return isQuotaKind(kind) && isQuotaScope(scope) ? { kind, scope } : null
}

/** A problem document as the contract defines it; anything else is not trusted as one. */
function asProblem(value: unknown, status: number): Problem | null {
  if (!isRecord(value)) return null
  const { type, title, status: bodyStatus, code, detail, requestId, quota: rawQuota, practice: rawPractice } = value
  if (!isProblemCode(code) || type !== problemType(code)) return null
  if (typeof title !== 'string' || bodyStatus !== status) return null
  if (detail !== undefined && typeof detail !== 'string') return null
  if (requestId !== undefined && typeof requestId !== 'string') return null
  const quota = rawQuota === undefined ? undefined : asQuota(rawQuota)
  if (quota === null) return null
  const practice = rawPractice === undefined ? undefined : asPractice(rawPractice)
  if (practice === null) return null
  return {
    type,
    title,
    status,
    code,
    ...(detail === undefined ? {} : { detail }),
    ...(requestId === undefined ? {} : { requestId }),
    ...(quota === undefined ? {} : { quota }),
    ...(practice === undefined ? {} : { practice }),
  }
}

function asGatewayError(value: unknown): GatewayError | null {
  return isRecord(value) && typeof value['message'] === 'string' ? { message: value['message'] } : null
}

function mediaType(response: Response): string {
  return (response.headers.get('Content-Type') ?? '').split(';')[0]?.trim().toLowerCase() ?? ''
}

function isJson(response: Response): boolean {
  return /^application\/(?:[\w.+-]+\+)?json$/.test(mediaType(response))
}

/** Problem codes whose responses say when to retry (api/openapi.yaml). */
const RETRY_AFTER_CODES: ReadonlySet<ProblemCode> = new Set<ProblemCode>(['quota_exceeded', 'service_unavailable'])

/** Retry-After as delta seconds (the only form the contract uses); null when absent or malformed. */
function retryAfter(response: Response): number | null {
  const raw = response.headers.get('Retry-After')?.trim()
  if (!raw || !DELTA_SECONDS.test(raw)) return null
  const seconds = Number(raw)
  return Number.isSafeInteger(seconds) && seconds >= 1 ? seconds : null
}

async function toApiError(response: Response): Promise<ApiError> {
  const receivedAt = new Date()
  const type = mediaType(response)
  const body: unknown = isJson(response) ? await response.json().catch(() => null) : null
  if (type === 'application/problem+json') {
    const problem = asProblem(body, response.status)
    const retryAfterSeconds = problem && RETRY_AFTER_CODES.has(problem.code) ? retryAfter(response) : null
    return new ApiError(response.status, { problem, retryAfterSeconds, receivedAt })
  }
  return new ApiError(response.status, { gateway: asGatewayError(body), receivedAt })
}

function scenarioPath(scenarioId: string): { scenarioId: string } {
  if (!SCENARIO_ID.test(scenarioId)) throw new Error('Scenario id does not match the API contract.')
  return { scenarioId }
}

function itemPath(itemId: string): { itemId: string } {
  if (!SCENARIO_ID.test(itemId)) throw new Error('Item id does not match the API contract.')
  return { itemId }
}

function roundPath(roundId: string): { roundId: string } {
  if (!ROUND_ID.test(roundId)) throw new Error('Round id does not match the API contract.')
  return { roundId }
}

export function createApiClient(options: ApiClientOptions) {
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS

  function buildUrl(template: string, path?: Record<string, string>, query?: Record<string, string>): string {
    const filled = template.replace(/\{(\w+)\}/g, (_, name: string) => {
      const value = path?.[name]
      if (value === undefined) throw new Error(`Missing path parameter ${name}.`)
      return encodeURIComponent(value)
    })
    const search = query ? `?${new URLSearchParams(query).toString()}` : ''
    return `${options.baseUrl}${filled}${search}`
  }

  async function send(url: string, init: RequestInit): Promise<Response> {
    try {
      return await fetch(url, { ...init, signal: AbortSignal.timeout(timeoutMs) })
    } catch (error) {
      // Checked by name: DOMException may come from another realm (tests, iframes).
      if (error instanceof Error && error.name === 'TimeoutError') {
        throw new NetworkError('The request timed out.', { cause: error })
      }
      throw new NetworkError('The API could not be reached.', { cause: error })
    }
  }

  /** The bearer token. A session that has ended is reported like a 401, so the app signs the visitor out. */
  async function accessToken(sentUnder: unknown): Promise<string> {
    try {
      return await options.getAccessToken()
    } catch (error) {
      if (isSessionEnded(error)) endSession(sentUnder)
      throw error
    }
  }

  /**
   * Ends the current session, unless the failing request was sent under an earlier one, or
   * under none: a signed in call made while signed out has no session to expire, so a sign
   * out stays an ordinary sign out.
   */
  function endSession(sentUnder: unknown) {
    if (sentUnder !== null && sentUnder !== undefined && options.currentSession() === sentUnder) options.onUnauthorized()
  }

  /**
   * Signed in requests under the session current when each starts (`bound` null), or only under
   * `bound.session`: a later step of an action that began under it (useSessionMutation) is
   * never sent once that session has ended, not even to fetch a token.
   */
  function requester(bound: { session: unknown } | null) {
    return async function request<M extends Method, P extends PathsWith<M>>(
      method: M,
      template: P,
      opts: RequestOptions<Operation<P, M>>,
    ): Promise<SuccessBody<Operation<P, M>>> {
      const { auth } = opts as { auth: boolean }
      if (!auth) return exchange(method, template, opts, null)
      const sentUnder = bound ? bound.session : options.currentSession()
      const stale = () => options.currentSession() !== sentUnder
      if (bound && stale()) throw new SessionChangedError('The session this action began under ended before this request was sent.')
      let result: SuccessBody<Operation<P, M>>
      try {
        result = await exchange(method, template, opts, sentUnder)
      } catch (error) {
        if (stale()) throw new SessionChangedError('The session changed while the request was on its way.', { cause: error })
        throw error
      }
      if (stale()) throw new SessionChangedError('The session changed while the request was on its way.')
      return result
    }
  }

  async function exchange<M extends Method, P extends PathsWith<M>>(
    method: M,
    template: P,
    opts: RequestOptions<Operation<P, M>>,
    sentUnder: unknown,
  ): Promise<SuccessBody<Operation<P, M>>> {
    const { auth, path, query, body } = opts as {
      auth: boolean
      path?: Record<string, string>
      query?: Record<string, string>
      body?: unknown
    }
    const headers = new Headers({ Accept: 'application/json' })
    if (auth) headers.set('Authorization', `Bearer ${await accessToken(sentUnder)}`)
    if (body !== undefined) headers.set('Content-Type', 'application/json')

    const response = await send(buildUrl(template, path, query), {
      method: method.toUpperCase(),
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })

    if (!response.ok) {
      const error = await toApiError(response)
      if (response.status === 401 && auth) endSession(sentUnder)
      throw error
    }
    if (mediaType(response) !== 'application/json') {
      throw new ApiError(response.status, { message: 'The API returned a response that is not JSON.' })
    }
    const parsed: unknown = await response.json().catch(() => INVALID_JSON)
    const violation = parsed === INVALID_JSON ? 'the body is not valid JSON' : responseViolation(method, template, response.status, parsed)
    if (violation !== null) {
      const error = new ContractError(response.status, violation)
      console.error(error)
      throw error
    }
    return parsed as SuccessBody<Operation<P, M>>
  }

  /** The calls, each sent through `request`. */
  function calls(request: ReturnType<typeof requester>) {
    return {
      async listDemoScenarios(type: ScenarioType) {
        const result = await request('get', '/v1/demo/scenarios', { auth: false, query: { type } })
        return result.scenarios
      },
      async submitDemoAttempt(scenarioId: string, verdict: Verdict) {
        return request('post', '/v1/demo/scenarios/{scenarioId}/attempts', {
          auth: false,
          path: scenarioPath(scenarioId),
          body: { verdict },
        })
      },
      async analyzeMessage(body: AnalysisRequest) {
        return request('post', '/v1/analyses', { auth: true, body })
      },
      /** Starts a round, or returns the round this id already started (a retried start). */
      async startRound(roundId: string, timeZone: string) {
        return request('post', '/v1/rounds', { auth: true, body: { roundId: roundPath(roundId).roundId, timeZone } })
      },
      async getCurrentRound() {
        return request('get', '/v1/rounds/current', { auth: true })
      },
      async answerRoundItem(roundId: string, itemId: string, verdict: Verdict) {
        return request('post', '/v1/rounds/{roundId}/items/{itemId}/answer', {
          auth: true,
          path: { ...roundPath(roundId), ...itemPath(itemId) },
          body: { verdict },
        })
      },
      async completeRound(roundId: string) {
        return request('post', '/v1/rounds/{roundId}/completion', { auth: true, path: roundPath(roundId) })
      },
      async addPracticePoolItem() {
        return request('post', '/v1/practice-pool/items', { auth: true })
      },
      async createPoolItemAudio(itemId: string) {
        return request('post', '/v1/practice-pool/items/{itemId}/audio', { auth: true, path: itemPath(itemId) })
      },
      async getProgression() {
        return request('get', '/v1/me/progression', { auth: true })
      },
      async listReviewItems() {
        const result = await request('get', '/v1/me/reviews', { auth: true })
        return result.items
      },
      async answerReviewItem(itemId: string, verdict: Verdict) {
        return request('post', '/v1/me/reviews/{itemId}/answer', { auth: true, path: itemPath(itemId), body: { verdict } })
      },
    }
  }

  return {
    ...calls(requester(null)),
    /** The same calls, sent only while `session` is the current one (SessionChangedError otherwise, with nothing sent). */
    bindTo: (session: unknown) => calls(requester({ session })),
  }
}

export type ApiClient = ReturnType<typeof createApiClient>
/** The calls of the client, without the binding (what a bound client is). */
export type ApiCalls = Omit<ApiClient, 'bindTo'>
