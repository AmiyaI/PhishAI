import { describe, expect, it } from 'vitest'
import { AuthError } from '../auth/errors.ts'
import { ANSWER_REFUSALS, START_REFUSALS, startIdOutlives } from '../features/round/roundState.ts'
import { problemBody } from '../test/fixtures.ts'
import { ApiError, ContractError, NetworkError, SessionChangedError } from './client.ts'
import { provesNothingRecorded, provesNothingRecordedByAny, requestMayHaveActed, type Refusal } from './outcome.ts'
import { PROBLEM_CODES, type KnownProblemCode } from './types.ts'

/** Every status an operation of the contract can answer with, and the successes a body can break. */
const STATUSES = [200, 201, 400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 504]

const problem = (status: number, code: KnownProblemCode) => new ApiError(status, { problem: problemBody(status, code) })

/**
 * Every failure the client can produce (src/api/client.ts and the token it asks for), by kind.
 * Only `problem` ones can prove anything; each other row is indefinite whatever its status.
 */
const INDEFINITE: [string, unknown][] = [
  ...STATUSES.map((status): [string, unknown] => [`a gateway answer ${String(status)}`, new ApiError(status, { gateway: { message: 'Service Unavailable' } })]),
  ...STATUSES.map((status): [string, unknown] => [`an unreadable body ${String(status)}`, new ApiError(status)]),
  ['a success that is not JSON (200)', new ApiError(200, { message: 'The API returned a response that is not JSON.' })],
  ['a success that is not JSON (201)', new ApiError(201, { message: 'The API returned a response that is not JSON.' })],
  ['a success that breaks the contract (200)', new ContractError(200, 'the body is not valid JSON')],
  ['a success that breaks the contract (201)', new ContractError(201, '/round: required')],
  ['the network', new NetworkError('The API could not be reached.')],
  ['a timeout', new NetworkError('The request timed out.')],
  ['a session that changed on the way', new SessionChangedError('The session changed while the request was on its way.')],
  ['a token that could not be read', new AuthError('signed-out', 'Signed out.')],
  ['a check made before sending', new Error('Round id does not match the API contract.')],
  ['something that is not an error', 'boom'],
  ['nothing', undefined],
]

describe('whether a failure proves nothing was recorded (the one rule for idempotency keys)', () => {
  const refusal: Refusal = { status: 409, codes: ['pool_exhausted', 'out_of_practice'] }

  it.each(INDEFINITE)('is indefinite for %s', (_, error) => {
    expect(provesNothingRecorded(error, refusal)).toBe(false)
  })

  // Every problem code on every status: only the refusal's own pairs are definite.
  const pairs = STATUSES.flatMap((status) => PROBLEM_CODES.map((code): [number, KnownProblemCode] => [status, code]))
  it.each(pairs)('a problem %i %s is definite only when the operation names it', (status, code) => {
    expect(provesNothingRecorded(problem(status, code), refusal)).toBe(status === 409 && refusal.codes.includes(code))
  })

  it('never takes a throttle, a 5xx or a broken success for proof, whatever an operation names', () => {
    const greedy: Refusal = { status: 429, codes: PROBLEM_CODES }
    expect(provesNothingRecorded(new ApiError(429, { gateway: { message: 'Too Many Requests' } }), greedy)).toBe(false)
    expect(provesNothingRecorded(new ContractError(201, 'x'), { status: 201, codes: PROBLEM_CODES })).toBe(false)
  })
})

describe('the id of a start that failed', () => {
  it.each(INDEFINITE)('is kept after %s: the round may have started', (_, error) => {
    expect(startIdOutlives(error)).toBe(true)
  })

  const pairs = STATUSES.flatMap((status) => PROBLEM_CODES.map((code): [number, KnownProblemCode] => [status, code]))
  it.each(pairs)('after a problem %i %s', (status, code) => {
    const definite = status === START_REFUSALS.status && START_REFUSALS.codes.includes(code)
    // Dropped only once no round has it and that start is over; pool_exhausted goes on after preparing.
    expect(startIdOutlives(problem(status, code))).toBe(!definite || code === 'pool_exhausted')
  })

  it('is dropped after out of practice, and kept on a throttle that follows a lost success', () => {
    expect(startIdOutlives(problem(409, 'out_of_practice'))).toBe(false)
    expect(startIdOutlives(problem(429, 'quota_exceeded'))).toBe(true)
    expect(startIdOutlives(new ApiError(429, { gateway: { message: 'Too Many Requests' } }))).toBe(true)
  })
})

describe('whether one request may have been recorded (a try, not its key)', () => {
  /** What only this try can know: it was never sent, or the gateway refused it before the application ran. */
  const definiteForThisTry = (error: unknown) =>
    error instanceof AuthError || (error instanceof ApiError && !(error instanceof ContractError) && error.gateway !== null && error.status >= 400 && error.status < 500)

  it.each(INDEFINITE)('after %s', (_, error) => {
    expect(requestMayHaveActed(error, ANSWER_REFUSALS)).toBe(!definiteForThisTry(error))
  })

  it('takes a gateway’s throttle and its authorizer for refusals of this try, never its 5xx', () => {
    expect(requestMayHaveActed(new ApiError(429, { gateway: { message: 'Too Many Requests' } }), [])).toBe(false)
    expect(requestMayHaveActed(new ApiError(401, { gateway: { message: 'Unauthorized' } }), [])).toBe(false)
    expect(requestMayHaveActed(new ApiError(503, { gateway: { message: 'Service Unavailable' } }), [])).toBe(true)
    expect(requestMayHaveActed(new ApiError(504, { gateway: { message: 'Endpoint request timed out' } }), [])).toBe(true)
  })

  const pairs = STATUSES.flatMap((status) => PROBLEM_CODES.map((code): [number, KnownProblemCode] => [status, code]))
  it.each(pairs)('after a problem %i %s: definite only when answerRoundItem names it', (status, code) => {
    const named = ANSWER_REFUSALS.some((refusal) => refusal.status === status && refusal.codes.includes(code))
    expect(requestMayHaveActed(problem(status, code), ANSWER_REFUSALS)).toBe(!named)
    expect(provesNothingRecordedByAny(problem(status, code), ANSWER_REFUSALS)).toBe(named)
  })
})
