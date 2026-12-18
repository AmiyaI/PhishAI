import type { VisitRead } from '../api/useVisitRead.ts'

/** What deciding about a round needs, from the full round (getCurrentRound) or its outline (progression's openRound). */
export type RoundFacts = { status: 'open' | 'expired' | 'closed'; answered: number; itemCount: number; expiresAt: string }

/**
 * The learner's round as one state machine, for every screen that offers to start or resume
 * one (Home's next step, the round page). Only a read made during this visit settles it:
 *
 *   unknown ─▶ loading ─▶ none | open | finished | expired
 *                 ▲  │
 *                 │  ▼
 *               failed   (retry: back to loading)
 *
 * - `unknown` and `loading`: show that it is loading, offer nothing.
 * - `failed`: the latest read failed, whatever an earlier one said. Show the error with a
 *   retry, and no start: a cached or earlier "no round" is not an answer, and a start would
 *   abandon a round another device opened.
 * - `none`: nothing was open at this read; a start is offered. The start reads again just before
 *   it is sent (RoundPage); a round another device opens after that read is still closed by the
 *   API until the start carries its server-side precondition (tracked follow-up, contract 1.7.0).
 * - `expired`: past its time with items unanswered; a start closes it. `open`: resume it.
 *   `finished`: every item answered (also after its expiry), only its completion is left, so
 *   its rewards come before any new round.
 */
export type RoundEntry<R> =
  | { kind: 'unknown' }
  | { kind: 'loading' }
  | { kind: 'failed'; error: unknown }
  | { kind: 'none' }
  | { kind: 'open' | 'finished' | 'expired'; round: R }

export type SettledRoundEntry<R> = Extract<RoundEntry<R>, { kind: 'none' | 'open' | 'finished' | 'expired' }>

/** Where a round the server reported stands now: the settled states, from the server's facts and the clock. */
export function settleRound<R>(round: R | null | undefined, facts: (round: R) => RoundFacts, now: number): SettledRoundEntry<R> {
  if (round === null || round === undefined) return { kind: 'none' }
  const { status, answered, itemCount, expiresAt } = facts(round)
  if (status === 'closed') return { kind: 'none' }
  if (answered >= itemCount) return { kind: 'finished', round }
  if (status === 'expired' || now >= Date.parse(expiresAt)) return { kind: 'expired', round }
  return { kind: 'open', round }
}

/** The round entry from this visit's read of it: the only way a screen learns whether a round is open. */
export function roundEntry<R>(read: VisitRead<R | null>, facts: (round: R) => RoundFacts, now: number): RoundEntry<R> {
  switch (read.kind) {
    case 'unknown':
    case 'loading':
    case 'failed':
      return read
    case 'read':
      return settleRound(read.data, facts, now)
  }
}

/** Whether the entry is settled, so an action that depends on it (start, resume) can be offered. */
export function isSettled<R>(entry: RoundEntry<R>): entry is SettledRoundEntry<R> {
  return entry.kind !== 'unknown' && entry.kind !== 'loading' && entry.kind !== 'failed'
}
