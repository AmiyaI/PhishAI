// A small fetch client whose paths, parameters, bodies and responses are all
// typed from the generated contract in ./schema.d.ts.
import type { paths } from './schema.d.ts'
import type { AnalysisRequest, Problem, ScenarioType, Verdict } from './types.ts'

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
const DEFAULT_TIMEOUT_MS = 30_000

export class ApiError extends Error {
  override name = 'ApiError'
  readonly status: number
  readonly problem: Problem | null

  constructor(status: number, problem: Problem | null, message?: string) {
    super(message ?? problem?.title ?? `The API responded with status ${status}.`)
    this.status = status
    this.problem = problem
  }

  get requestId(): string | undefined {
    return this.problem?.requestId
  }
}

export class NetworkError extends Error {
  override name = 'NetworkError'
}

export type ApiClientOptions = {
  baseUrl: string
  /** Resolves the current Cognito access token, or rejects when there is no session. */
  getAccessToken: () => Promise<string>
  /** Called when a signed in call is rejected with 401, so the session can be cleared. */
  onUnauthorized: () => void
  timeoutMs?: number
}

function isProblem(value: unknown): value is Problem {
  if (typeof value !== 'object' || value === null) return false
  const record = value as Record<string, unknown>
  return typeof record['title'] === 'string' && typeof record['status'] === 'number' && typeof record['type'] === 'string'
}

function isJson(response: Response): boolean {
  const type = response.headers.get('Content-Type') ?? ''
  return /^application\/(?:[\w.+-]+\+)?json\b/i.test(type)
}

function scenarioPath(scenarioId: string): { scenarioId: string } {
  if (!SCENARIO_ID.test(scenarioId)) throw new Error('Scenario id does not match the API contract.')
  return { scenarioId }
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

  async function request<M extends Method, P extends PathsWith<M>>(
    method: M,
    template: P,
    opts: RequestOptions<Operation<P, M>>,
  ): Promise<SuccessBody<Operation<P, M>>> {
    const { auth, path, query, body } = opts as {
      auth: boolean
      path?: Record<string, string>
      query?: Record<string, string>
      body?: unknown
    }
    const headers = new Headers({ Accept: 'application/json' })
    if (auth) headers.set('Authorization', `Bearer ${await options.getAccessToken()}`)
    if (body !== undefined) headers.set('Content-Type', 'application/json')

    const response = await send(buildUrl(template, path, query), {
      method: method.toUpperCase(),
      headers,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })

    if (!response.ok) {
      const parsed: unknown = isJson(response) ? await response.json().catch(() => null) : null
      if (response.status === 401 && auth) options.onUnauthorized()
      throw new ApiError(response.status, isProblem(parsed) ? parsed : null)
    }
    if (!isJson(response)) {
      throw new ApiError(response.status, null, 'The API returned a response that is not JSON.')
    }
    return (await response.json()) as SuccessBody<Operation<P, M>>
  }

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
    async generateScenario(type: ScenarioType) {
      return request('post', '/v1/scenarios', { auth: true, body: { type } })
    },
    async submitAttempt(scenarioId: string, verdict: Verdict) {
      return request('post', '/v1/scenarios/{scenarioId}/attempts', {
        auth: true,
        path: scenarioPath(scenarioId),
        body: { verdict },
      })
    },
    async getScenarioAudio(scenarioId: string) {
      return request('get', '/v1/scenarios/{scenarioId}/audio', { auth: true, path: scenarioPath(scenarioId) })
    },
    async getProgress() {
      return request('get', '/v1/me/progress', { auth: true })
    },
    async analyzeMessage(body: AnalysisRequest) {
      return request('post', '/v1/analyses', { auth: true, body })
    },
  }
}

export type ApiClient = ReturnType<typeof createApiClient>
