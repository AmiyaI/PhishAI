import { AuthError } from '../auth/errors.ts'
import { ApiError, ContractError, NetworkError } from './client.ts'
import { provesNothingRecordedByAny, type Refusal } from './outcome.ts'
import { describeReset, describeWait } from './resetTime.ts'
import type { KnownQuotaScope, ProblemCode, QuotaScope } from './types.ts'

/**
 * What to say for a failed call. A problem `code` is the most specific signal,
 * then the HTTP status (the only signal for responses API Gateway produced
 * itself), then the fallback.
 */
export type ErrorCopy = {
  fallback: string
  code?: Partial<Record<ProblemCode, string>>
  status?: Partial<Record<number, string>>
  /**
   * A refused paid call, by whose limit refused it (the problem's quota.scope):
   * the learner's own, their team's share, or the one all accounts share. Wins over
   * code.quota_exceeded, which is only used when the response did not say.
   */
  quota?: Record<Exclude<KnownQuotaScope, 'team'>, string> & { team?: string }
  /**
   * For a call the server may have carried out although its answer never arrived or says
   * nothing definite (a write whose commit can come before a failure): `message` replaces
   * every other description except for the `refusals`, the answers the operation's
   * contract says prove this request did nothing (outcome.ts). The network, a timeout,
   * every 5xx, a gateway's own answer and a success the site cannot read then all get
   * `message`, which must say the outcome is unknown, never that nothing was saved.
   */
  unknownOutcome?: { message: string; refusals: readonly Refusal[] }
}

export type ErrorDescription = { message: string; reference: string | null }

/**
 * A response the site cannot read: the API and the site are different versions for a
 * moment (a deploy or a rollback, docs/architecture.md). The same on every screen, and
 * never overridden by a screen's copy, which describes failures of its own call.
 */
export const CONTRACT_MESSAGE = 'PhishAI is being updated right now. Try again in a moment.'

/** Messages that mean the same thing on every screen. A screen's own copy wins. */
const SHARED_CODE_COPY: Partial<Record<ProblemCode, string>> = {
  quota_exceeded: 'You have reached today’s limit.',
  content_blocked: 'The safety filter stopped this request. Change what you sent and try again.',
  upstream_error: 'The AI service did not answer properly. Try again in a moment.',
  // Storage stayed busy before the request's write, so nothing was saved and trying again
  // is safe (a daily limit may have counted it: the problem's detail says so); the wait is
  // appended. A screen whose write can commit before a failure uses unknownOutcome instead.
  service_unavailable: 'PhishAI is busy right now and nothing was saved.',
}

/** A quota refusal by whose limit it was, when the screen has no copy of its own. */
const SHARED_QUOTA_COPY: Record<KnownQuotaScope, string> = {
  user: 'You have used your daily limit.',
  global: 'PhishAI has reached today’s limit for everyone.',
  team: 'Your team has used its share of today’s limit.',
}

/** Statuses API Gateway answers itself, with a GatewayError body and no code. */
const SHARED_STATUS_COPY: Partial<Record<number, string>> = {
  401: 'Your session ended. Sign in again to continue.',
  429: 'Too many requests right now. Wait a few seconds, then try again.',
  503: 'PhishAI is busy right now. Try again in a moment.',
}

/** The sentence that says when a daily quota resets, or null when the response did not say. */
export function quotaResetMessage(error: unknown, timeZone?: string): string | null {
  if (!(error instanceof ApiError) || error.code !== 'quota_exceeded' || error.retryAfterSeconds === null) return null
  return describeReset(error.retryAfterSeconds, { now: error.receivedAt, timeZone })
}

/** "Try again in 2 seconds." for a busy service, or null when the response did not say. */
export function retryWaitMessage(error: unknown): string | null {
  if (!(error instanceof ApiError) || error.code !== 'service_unavailable' || error.retryAfterSeconds === null) return null
  return describeWait(error.retryAfterSeconds)
}

export function isQuotaExceeded(error: unknown): error is ApiError {
  return error instanceof ApiError && error.code === 'quota_exceeded'
}

/** The client only keeps a scope this build knows (client.ts); the type is open. */
function isKnownScope(scope: QuotaScope | undefined): scope is KnownQuotaScope {
  return scope !== undefined && Object.hasOwn(SHARED_QUOTA_COPY, scope)
}

function codeMessage(error: ApiError, code: ProblemCode, copy: ErrorCopy): string | undefined {
  const scope = code === 'quota_exceeded' ? error.quota?.scope : undefined
  if (isKnownScope(scope)) return copy.quota?.[scope] ?? SHARED_QUOTA_COPY[scope]
  return copy.code?.[code] ?? SHARED_CODE_COPY[code]
}

function apiMessage(error: ApiError, copy: ErrorCopy): string {
  const code = error.code
  if (code) {
    const byCode = codeMessage(error, code, copy)
    if (byCode) {
      const when =
        code === 'service_unavailable' ? (retryWaitMessage(error) ?? 'Try again in a moment.') : quotaResetMessage(error)
      return when ? `${byCode} ${when}` : byCode
    }
  }
  return copy.status?.[error.status] ?? SHARED_STATUS_COPY[error.status] ?? copy.fallback
}

/** Turns a failed call into a specific message: what failed and what to do next. */
export function describeError(error: unknown, copy: ErrorCopy): ErrorDescription {
  const unknown = copy.unknownOutcome
  if (unknown && !provesNothingRecordedByAny(error, unknown.refusals)) {
    const reference = error instanceof ApiError ? (error.requestId ?? null) : null
    return { message: unknown.message, reference }
  }
  if (error instanceof NetworkError) {
    const message =
      error.message === 'The request timed out.'
        ? 'The request took too long. Try again.'
        : 'Could not reach PhishAI. Check your connection and try again.'
    return { message, reference: null }
  }
  if (error instanceof AuthError) return { message: error.message, reference: null }
  if (error instanceof ContractError) return { message: CONTRACT_MESSAGE, reference: null }
  if (error instanceof ApiError) return { message: apiMessage(error, copy), reference: error.requestId ?? null }
  return { message: copy.fallback, reference: null }
}
