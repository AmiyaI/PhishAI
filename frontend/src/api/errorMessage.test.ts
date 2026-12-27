import { describe, expect, it } from 'vitest'
import { AuthError } from '../auth/errors.ts'
import { problemBody } from '../test/fixtures.ts'
import { ApiError, ContractError, NetworkError } from './client.ts'
import { describeError, isQuotaExceeded, quotaResetMessage, retryWaitMessage, type ErrorCopy } from './errorMessage.ts'

const COPY: ErrorCopy = {
  code: { upstream_error: 'The model failed.', quota_exceeded: 'Today’s checks are used up.' },
  quota: { user: 'You used today’s checks.', global: 'Everyone’s checks are used up for today.' },
  status: { 404: 'Gone.', 502: 'Screen specific 502.' },
  fallback: 'Something failed.',
}

const receivedAt = new Date('2026-11-23T15:48:00Z')

function words(text: string): string {
  return text.replace(/\s/g, ' ')
}

describe('describeError', () => {
  it('prefers the problem code over the status', () => {
    const error = new ApiError(502, { problem: problemBody(502, 'upstream_error', { requestId: 'req-1' }) })
    expect(describeError(error, COPY)).toEqual({ message: 'The model failed.', reference: 'req-1' })
  })

  it('uses the status for a gateway error, which has no code', () => {
    const error = new ApiError(502, { gateway: { message: 'Internal Server Error' } })
    expect(describeError(error, COPY)).toEqual({ message: 'Screen specific 502.', reference: null })
  })

  it('uses the status when the code has no copy', () => {
    const error = new ApiError(404, { problem: problemBody(404, 'not_found') })
    expect(describeError(error, COPY).message).toBe('Gone.')
  })

  it('appends when a daily quota resets', () => {
    const error = new ApiError(429, {
      problem: problemBody(429, 'quota_exceeded'),
      retryAfterSeconds: 3 * 3600 + 12 * 60,
      receivedAt,
    })
    expect(isQuotaExceeded(error)).toBe(true)
    expect(words(quotaResetMessage(error, 'UTC') ?? '')).toBe('It resets in 3 hours and 12 minutes, at 7:00 PM.')
    expect(describeError(error, COPY).message).toMatch(/^You used today’s checks\. It resets in 3 hours and 12 minutes, at /)
  })

  it('says whose limit it is from the quota scope', () => {
    const global = new ApiError(429, {
      problem: problemBody(429, 'quota_exceeded', { quota: { kind: 'model', scope: 'global' } }),
      receivedAt,
    })
    expect(describeError(global, COPY).message).toBe('Everyone’s checks are used up for today.')
    // Without screen copy, the shared copy still tells the two apart.
    expect(describeError(global, { fallback: 'Failed.' }).message).toBe('PhishAI has reached today’s limit for everyone.')
    const own = new ApiError(429, { problem: problemBody(429, 'quota_exceeded'), receivedAt })
    expect(describeError(own, { fallback: 'Failed.' }).message).toBe('You have used your daily limit.')
    // Team mode: neither the person's own limit nor everyone's.
    const team = new ApiError(429, { problem: problemBody(429, 'quota_exceeded', { quota: { kind: 'model', scope: 'team' } }), receivedAt })
    expect(describeError(team, { fallback: 'Failed.' }).message).toMatch(/your team/i)
    // A scope this build does not know: no claim about whose it is.
    const unknown = new ApiError(429, { problem: problemBody(429, 'quota_exceeded', { quota: { kind: 'model', scope: 'region' } }), receivedAt })
    expect(describeError(unknown, { fallback: 'Failed.' }).message).toBe('You have reached today’s limit.')
  })

  it('makes no claim about whose limit it is when the scope is missing', () => {
    const withoutScope = problemBody(429, 'quota_exceeded')
    delete withoutScope.quota
    const error = new ApiError(429, { problem: withoutScope, receivedAt })
    expect(describeError(error, COPY).message).toBe('Today’s checks are used up.')
    expect(describeError(error, { fallback: 'Failed.' }).message).toBe('You have reached today’s limit.')
  })

  it('does not invent a reset time when Retry-After was missing', () => {
    const error = new ApiError(429, { problem: problemBody(429, 'quota_exceeded'), receivedAt })
    expect(quotaResetMessage(error)).toBeNull()
    expect(describeError(error, COPY).message).toBe('You used today’s checks.')
  })

  it('says the service is busy and when to try again on service_unavailable', () => {
    const error = new ApiError(503, {
      problem: problemBody(503, 'service_unavailable', { requestId: 'req-busy' }),
      retryAfterSeconds: 2,
      receivedAt,
    })
    expect(retryWaitMessage(error)).toBe('Try again in 2 seconds.')
    expect(describeError(error, { fallback: 'Failed.' })).toEqual({
      message: 'PhishAI is busy right now and nothing was saved. Try again in 2 seconds.',
      reference: 'req-busy',
    })
    expect(isQuotaExceeded(error)).toBe(false)
  })

  it('still says busy, without a time, when service_unavailable has no Retry-After', () => {
    const error = new ApiError(503, { problem: problemBody(503, 'service_unavailable') })
    expect(retryWaitMessage(error)).toBeNull()
    expect(describeError(error, { fallback: 'Failed.' }).message).toBe(
      'PhishAI is busy right now and nothing was saved. Try again in a moment.',
    )
  })

  it('treats a gateway 503 as busy too', () => {
    const error = new ApiError(503, { gateway: { message: 'Service Unavailable' } })
    expect(describeError(error, { fallback: 'Failed.' }).message).toBe('PhishAI is busy right now. Try again in a moment.')
  })

  it('tells gateway throttling apart from the daily quota', () => {
    const error = new ApiError(429, { gateway: { message: 'Too Many Requests' } })
    expect(isQuotaExceeded(error)).toBe(false)
    expect(describeError(error, COPY).message).toBe('Too many requests right now. Wait a few seconds, then try again.')
  })

  it('has shared copy for content_blocked and upstream_error', () => {
    const blocked = new ApiError(422, { problem: problemBody(422, 'content_blocked') })
    const upstream = new ApiError(502, { problem: problemBody(502, 'upstream_error') })
    const copy: ErrorCopy = { fallback: 'Failed.' }
    expect(describeError(blocked, copy).message).toBe(
      'The safety filter stopped this request. Change what you sent and try again.',
    )
    expect(describeError(upstream, copy).message).toBe('The AI service did not answer properly. Try again in a moment.')
  })

  it('says the session ended on a gateway 401', () => {
    const error = new ApiError(401, { gateway: { message: 'Unauthorized' } })
    expect(describeError(error, { fallback: 'Failed.' }).message).toBe('Your session ended. Sign in again to continue.')
  })

  it('says to try again in a moment when a response breaks the contract, whatever the screen', () => {
    const error = new ContractError(200, '$.scenarios[0].organization is missing')
    expect(describeError(error, COPY)).toEqual({ message: 'PhishAI is being updated right now. Try again in a moment.', reference: null })
  })

  it('falls back when nothing more specific applies', () => {
    expect(describeError(new ApiError(418), COPY).message).toBe('Something failed.')
    expect(describeError(new Error('boom'), COPY)).toEqual({ message: 'Something failed.', reference: null })
  })

  it('describes network and auth failures', () => {
    expect(describeError(new NetworkError('The request timed out.'), COPY).message).toBe('The request took too long. Try again.')
    expect(describeError(new NetworkError('The API could not be reached.'), COPY).message).toBe(
      'Could not reach PhishAI. Check your connection and try again.',
    )
    expect(describeError(new AuthError('signed-out', 'Signed out.'), COPY).message).toBe('Signed out.')
  })
})
