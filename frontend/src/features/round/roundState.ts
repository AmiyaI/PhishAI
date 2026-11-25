import { ApiError } from '../../api/client.ts'
import type { Round, RoundAnswerResult, RoundSummary } from '../../api/types.ts'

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

/** Past its expiry, by the server's status or the clock: answers would be refused. */
export function isExpired(round: Round, now: number): boolean {
  return round.status === 'expired' || now >= Date.parse(round.expiresAt)
}

/**
 * What the round screen shows. Built only from what the server said (the open round and
 * its graded answers, a summary) and the item the learner is looking at, so a reload or a
 * second device lands on the same screen: the first unanswered item, or the finish.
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
  /** undefined while loading; null when no round is open. */
  round: Round | null | undefined
  error: unknown
  summary: { summary: RoundSummary; itemCount: number } | null
  /** The item the learner moved to, or null to follow the round (its first unanswered item). */
  position: number | null
  now: number
}

export function roundView({ round, error, summary, position, now }: RoundViewInput): RoundView {
  if (summary) return { kind: 'summary', ...summary }
  if (round === undefined) return error ? { kind: 'failed', error } : { kind: 'loading' }
  if (round === null || round.status === 'closed') return { kind: 'none' }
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
 * Whether the id of a start that failed is kept for the next try. A refusal (a 4xx) is a
 * definite outcome: nothing was started, so the next start is a new one. `pool_exhausted` is
 * the exception, the same start resumes after preparing. Anything else (the network, a
 * timeout, a 5xx, a response that could not be read) leaves it unknown whether the server
 * started the round, so the retry must send the same id: the API then returns that round
 * instead of abandoning an unseen one for another.
 */
export function startIdOutlives(error: unknown): boolean {
  if (!(error instanceof ApiError)) return true
  return error.status >= 500 || error.code === 'pool_exhausted'
}
