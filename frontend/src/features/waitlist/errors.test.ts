import { describe, expect, it } from 'vitest'
import { problemBody } from '../../test/fixtures.ts'
import { ApiError, ContractError, NetworkError } from '../../api/client.ts'
import { describeError } from '../../api/errorMessage.ts'
import type { KnownProblemCode } from '../../api/types.ts'
import { waitlistErrors } from './content.ts'
import { WAITLIST_ERRORS } from './errors.ts'

function apiProblem(status: number, code: KnownProblemCode, extra: Parameters<typeof problemBody>[2] = {}): ApiError {
  return new ApiError(status, { problem: problemBody(status, code, extra) })
}

// One case per outcome class of joinWaitlist (review round four). Only the contract's
// refusals, which come before anything is stored, are described as refusals, and those
// speak of this request; every other failure is an unknown outcome.
describe('a failed join', () => {
  it.each([
    ['a refused address (400)', apiProblem(400, 'validation_error'), waitlistErrors.invalid],
    ['open sign up (409)', apiProblem(409, 'signup_open'), waitlistErrors.signupOpen],
    ['a full list (409)', apiProblem(409, 'waitlist_full'), waitlistErrors.full],
    ['the network limit (429)', apiProblem(429, 'quota_exceeded', { quota: { kind: 'waitlist', scope: 'user' } }), waitlistErrors.networkLimit],
    ['the limit for everyone (429)', apiProblem(429, 'quota_exceeded', { quota: { kind: 'waitlist', scope: 'global' } }), waitlistErrors.everyoneLimit],
  ])('describes %s as a refusal of this request', (_, error, message) => {
    expect(describeError(error, WAITLIST_ERRORS).message).toBe(message)
  })

  it.each<[string, unknown]>([
    ['the network', new NetworkError('Failed to fetch')],
    ['a timeout', new NetworkError('The request timed out.')],
    ['a 500', apiProblem(500, 'internal_error')],
    ['busy storage (503)', apiProblem(503, 'service_unavailable')],
    ['a 502 from the model path', apiProblem(502, 'upstream_error')],
    ['a gateway 502', new ApiError(502, { gateway: { message: 'Bad Gateway' } })],
    ['a gateway 503', new ApiError(503, { gateway: { message: 'Service Unavailable' } })],
    ['a gateway 504', new ApiError(504, { gateway: { message: 'Gateway Timeout' } })],
    ['gateway throttling (429 without a code)', new ApiError(429, { gateway: { message: 'Too Many Requests' } })],
    ['a 409 with another code', apiProblem(409, 'conflict')],
    ['a receipt that breaks the contract', new ContractError(202, 'status')],
    ['anything else', new Error('boom')],
  ])('describes %s as an unknown outcome that is safe to retry', (_, error) => {
    const { message } = describeError(error, WAITLIST_ERRORS)
    expect(message).toBe(waitlistErrors.unknown)
    expect(message).toMatch(/could not confirm/)
    expect(message).toMatch(/again is safe/)
  })

  it('keeps the request id of an unknown outcome for support', () => {
    const error = apiProblem(500, 'internal_error', { requestId: 'req-42' })
    expect(describeError(error, WAITLIST_ERRORS).reference).toBe('req-42')
  })
})
