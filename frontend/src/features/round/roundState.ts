import { ApiError } from '../../api/client.ts'
import { provesNothingRecorded, type Refusal } from '../../api/outcome.ts'
import type { Round, RoundAnswerResult, RoundSummary } from '../../api/types.ts'
import type { RoundEntry, RoundFacts } from '../../progression/roundEntry.ts'

/** The index of the first item without an answer, or -1 when every item has one. */
export function firstUnanswered(round: Round): number {
  return round.items.findIndex((item) => item.result === undefined)
}

/** Every item has an answer: the round counted when its last was answered, and only its completion is left (also after its expiry). */
export function isComplete(round: Round): boolean {
  return firstUnanswered(round) === -1
}

export function answeredCount(round: Round): number {
  return round.items.filter((item) => item.result !== undefined).length
}

/** XP the round's answers have earned so far, as the server paid it. */
export function answersXp(round: Round): number {
  return round.items.reduce((total, item) => total + (item.result?.xpAwarded ?? 0), 0)
}

/** The round with one item's graded result recorded, leaving every other item as it was. */
export function withResult(round: Round, itemId: string, result: RoundAnswerResult): Round {
  return { ...round, items: round.items.map((item) => (item.scenario.id === itemId ? { ...item, result } : item)) }
}

/** The facts the round entry is decided on (roundEntry.ts). */
export function roundFacts(round: Round): RoundFacts {
  return { status: round.status, answered: answeredCount(round), itemCount: round.items.length, expiresAt: round.expiresAt }
}

/** Past its expiry, by the server's status or the clock: answers would be refused. */
export function isExpired(round: Round, now: number): boolean {
  return round.status === 'expired' || now >= Date.parse(round.expiresAt)
}

/**
 * What the round screen shows. Built only from what the server said during this visit (the
 * round entry, roundEntry.ts: the open round and its graded answers, a summary) and the item
 * the learner is looking at, so a reload or a second device lands on the same screen: the
 * first unanswered item, or the finish. Nothing is offered before the entry is settled.
 */
export type RoundView =
  | { kind: 'loading' }
  | { kind: 'failed'; error: unknown }
  | { kind: 'summary'; summary: RoundSummary; itemCount: number }
  /** No round is open. */
  | { kind: 'none' }
  | { kind: 'expired'; round: Round }
  /** One item, unanswered (deciding) or answered (its feedback). */
  | { kind: 'item'; round: Round; index: number; last: boolean }
  /** Every item is answered and the learner has seen the last feedback: close the round. */
  | { kind: 'finish'; round: Round }

export type RoundViewInput = {
  entry: RoundEntry<Round>
  summary: { summary: RoundSummary; itemCount: number } | null
  /** The item the learner moved to, or null to follow the round (its first unanswered item). */
  position: number | null
  now: number
}

export function roundView({ entry, summary, position, now }: RoundViewInput): RoundView {
  if (summary) return { kind: 'summary', ...summary }
  switch (entry.kind) {
    case 'unknown':
    case 'loading':
      return { kind: 'loading' }
    case 'failed':
      return { kind: 'failed', error: entry.error }
    case 'none':
      return { kind: 'none' }
    case 'open':
    case 'finished':
    case 'expired':
      break
  }
  const { round } = entry
  const next = firstUnanswered(round)
  // An answered item stays on screen (its feedback) until the learner moves on.
  const index = position !== null && position < round.items.length ? position : next
  if (index === -1) return { kind: 'finish', round }
  const item = round.items[index]
  // Answers are refused after expiry; feedback already given stays readable.
  if (item?.result === undefined && isExpired(round, now)) return { kind: 'expired', round }
  return { kind: 'item', round, index, last: index === round.items.length - 1 }
}

/** Where "next" goes from an item: the next unanswered one, or the finish. */
export function nextPosition(round: Round, index: number): number | 'finish' {
  const later = round.items.findIndex((item, at) => at > index && item.result === undefined)
  if (later !== -1) return later
  const earlier = firstUnanswered(round)
  return earlier === -1 ? 'finish' : earlier
}

/** The time zone the streak and daily limits follow, as the browser reports it. */
export function browserTimeZone(): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone
  // The contract's shape; anything else is sent as the name browsers use when they cannot tell,
  // which the API accepts and answers by keeping the zone it has (api/openapi.yaml, TimeZone).
  return typeof zone === 'string' && zone.length <= 64 && /^[A-Za-z0-9_+-]+(\/[A-Za-z0-9_+-]+)*$/.test(zone) ? zone : 'Etc/Unknown'
}

/** A new round id: a lowercase UUID, as the contract asks, chosen once per start so a retry returns the same round. */
export function newRoundId(): string {
  return crypto.randomUUID().toLowerCase()
}

/**
 * startRound's refusals that settle whether a round has the id: the API looks the id up
 * before anything else and answers a known one with 200, so these say no round has it
 * (api/openapi.yaml, startRound: "Nothing was changed").
 */
export const START_REFUSALS: Refusal = { status: 409, codes: ['pool_exhausted', 'out_of_practice'] }

/**
 * answerRoundItem's refusals, each of which says this answer was not recorded
 * (api/openapi.yaml and the problems the API maps to them): invalid input (400), a token
 * without a subject (401), no such round or item (404), a round that expired or closed first
 * (409: "Nothing was recorded"), a daily quota (429: "Nothing was counted") and storage that
 * stayed busy through the server's retries (503 `service_unavailable`: "nothing was saved").
 * Read through requestMayHaveActed, one try at a time.
 */
export const ANSWER_REFUSALS: readonly Refusal[] = [
  { status: 400, codes: ['validation_error'] },
  { status: 401, codes: ['unauthenticated'] },
  { status: 404, codes: ['not_found'] },
  { status: 409, codes: ['conflict'] },
  { status: 429, codes: ['quota_exceeded'] },
  { status: 503, codes: ['service_unavailable'] },
]

/**
 * Whether the id of a start that failed is kept for the next try. It is kept until the outcome
 * is definite (provesNothingRecorded): anything that may have started the round (the network,
 * a timeout, a 5xx, a throttle, a response that could not be read or broke the contract, a
 * session that changed) keeps it, so the retry sends the same id and the API returns that
 * round instead of abandoning an unseen one for another. Of the refusals that settle it,
 * `pool_exhausted` still keeps it: the same start goes on once preparing made the round.
 */
export function startIdOutlives(error: unknown): boolean {
  if (!provesNothingRecorded(error, START_REFUSALS)) return true
  return error instanceof ApiError && error.code === 'pool_exhausted'
}
