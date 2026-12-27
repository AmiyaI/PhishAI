import { ApiError } from '../../api/client.ts'
import type { ErrorCopy } from '../../api/errorMessage.ts'
import type { Refusal } from '../../api/outcome.ts'
import type { ProblemCode } from '../../api/types.ts'

/** The answers the contract says prove a team change did nothing (api/openapi.yaml, /v1/team). */
const REFUSALS: readonly Refusal[] = [
  { status: 400, codes: ['validation_error'] },
  { status: 404, codes: ['not_found', 'invitation_not_valid'] },
  { status: 409, codes: ['conflict', 'already_in_team', 'team_full'] },
  { status: 503, codes: ['service_unavailable'] },
]

/** One answer for "not in a team", "not your role" and "no such thing here": the API never says which. */
export const GONE = 'That is not there any more, or your role in the team has changed.'

/** Copy for a read of a team page. */
export function readErrors(fallback: string): ErrorCopy {
  return { fallback, code: { not_found: GONE } }
}

/**
 * Copy for a change to the team. A failure that does not prove the change was refused (the
 * network, a timeout, a 5xx) says so: `unknown` tells the person where to look before trying again.
 */
export function changeErrors(unknown: string, code: Partial<Record<ProblemCode, string>> = {}): ErrorCopy {
  return { fallback: unknown, code: { not_found: GONE, ...code }, unknownOutcome: { message: unknown, refusals: REFUSALS } }
}

/** Whether the API said the caller's place in the team is not what this page thought. */
export function isGone(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404 && error.code === 'not_found'
}
