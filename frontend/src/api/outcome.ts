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
