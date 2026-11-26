import { AuthError } from '../auth/errors.ts'
import { ApiError, ContractError } from './client.ts'
import type { ProblemCode } from './types.ts'

/**
 * A refusal an operation's contract says leaves nothing recorded for the request's key: its
 * status and the problem codes that, on that status, prove it.
 */
export type Refusal = { status: number; codes: readonly ProblemCode[] }

/**
 * The one rule for a failed request the server may have acted on, such as a start that chose
 * its round id, or a completion the page remembers: is its outcome definite? Only a problem
 * the application itself sent, with the status and code the operation names in `refusal`,
 * proves that nothing is recorded for the key, so the key may be dropped or replaced. Every
 * other failure is indefinite and the key is kept: the network or a timeout (NetworkError),
 * any 5xx, a 429 (a throttle says nothing about an earlier try whose answer was lost), a 401,
 * a gateway's own answer, a success whose body was not JSON or broke the contract (a 2xx
 * ApiError or ContractError: the server did act), a session that changed on the way
 * (SessionChangedError), a token that could not be read, and anything else.
 */
export function provesNothingRecorded(error: unknown, refusal: Refusal): boolean {
  if (!(error instanceof ApiError) || error instanceof ContractError) return false
  const code = error.code
  return error.status === refusal.status && code !== null && refusal.codes.includes(code)
}

/** provesNothingRecorded for an operation whose contract names several refusals. */
export function provesNothingRecordedByAny(error: unknown, refusals: readonly Refusal[]): boolean {
  return refusals.some((refusal) => provesNothingRecorded(error, refusal))
}

/**
 * The same rule asked of one request rather than of its key: may the server have recorded what
 * THIS request sent? Where provesNothingRecorded is about the key (an earlier try with it may
 * have been recorded whatever this one met), this asks only about this try, so two more
 * outcomes are definite here: a request that was never sent (the token could not be had,
 * AuthError, thrown before anything leaves the page) and a gateway's own refusal (a 4xx API
 * Gateway answered itself, a throttle or its authorizer: the application never ran). Every
 * outcome provesNothingRecordedByAny calls indefinite otherwise stays so: a success, the
 * network or a timeout, any 5xx but a refusal the operation names, a body that was not JSON or
 * broke the contract, a session that changed on the way, and anything else.
 */
export function requestMayHaveActed(error: unknown, refusals: readonly Refusal[]): boolean {
  if (error instanceof AuthError) return false
  if (error instanceof ApiError && !(error instanceof ContractError) && error.gateway !== null && error.status >= 400 && error.status < 500) return false
  return !provesNothingRecordedByAny(error, refusals)
}
