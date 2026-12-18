import type { OpenRound, Practice, Progression } from '../api/types.ts'
import { settleRound, type RoundFacts, type SettledRoundEntry } from './roundEntry.ts'

/** The facts of progression's outline of the open round. */
export function openRoundFacts(round: OpenRound): RoundFacts {
  return { status: round.status, answered: round.answered, itemCount: round.itemCount, expiresAt: round.expiresAt }
}

/** Where progression's open round stands now (roundEntry.ts): the one classification Home and the round page share. */
export function openRoundEntry(progression: Pick<Progression, 'openRound'>, now: number = Date.now()): SettledRoundEntry<OpenRound> {
  return settleRound(progression.openRound, openRoundFacts, now)
}

/**
 * The one thing the home screen offers next, always from what the API reports right now:
 * an open round first (it is the learner's and keeps its answers), then whether practice
 * is ready, being prepared, or used up. Never a guess: a round that is preparing says how
 * many new scenarios it still needs, and one that cannot be prepared today says so.
 */
export type NextStep =
  | { kind: 'resume'; round: OpenRound }
  /** The open round ran past its 30 minutes; starting a new one closes it. */
  | { kind: 'expired'; round: OpenRound }
  /** Every item is answered but the round was not completed: it counted when its last item was answered, and its rewards are still to be seen. */
  | { kind: 'finished'; round: OpenRound }
  | { kind: 'start' }
  /** New scenarios must be made first, and today's limits allow at least one. */
  | { kind: 'prepare'; itemsNeeded: number; fillsAvailable: number }
  /** New scenarios must be made first, and today's limits allow none. */
  | { kind: 'wait'; itemsNeeded: number }
  /** Every message has been met; `nextRevisitAt` says when stories met before come back (contract 1.9.0). */
  | { kind: 'out-of-practice'; nextRevisitAt: string | null }

export function nextStep(progression: Pick<Progression, 'openRound' | 'practice'>, now: number = Date.now()): NextStep {
  const entry = openRoundEntry(progression, now)
  switch (entry.kind) {
    case 'open':
      return { kind: 'resume', round: entry.round }
    case 'finished':
    case 'expired':
      return { kind: entry.kind, round: entry.round }
    case 'none':
      return practiceStep(progression.practice)
  }
}

export function practiceStep(practice: Practice): Exclude<NextStep, { kind: 'resume' | 'expired' | 'finished' }> {
  switch (practice.status) {
    case 'ready':
      return { kind: 'start' }
    case 'preparing':
      return practice.fillsAvailable > 0
        ? { kind: 'prepare', itemsNeeded: practice.itemsNeeded, fillsAvailable: practice.fillsAvailable }
        : { kind: 'wait', itemsNeeded: practice.itemsNeeded }
    case 'out_of_practice':
      return { kind: 'out-of-practice', nextRevisitAt: practice.nextRevisitAt ?? null }
  }
}

/**
 * Whether the learner can play a round at all right now: an open round or practice that is
 * ready or can be prepared today; `limit` when today's limit for writing new messages is used
 * up (it resets at midnight UTC); `none` when every message has been met. What a streak
 * asks of the learner depends on it.
 */
export type RoundAvailability = 'available' | 'limit' | 'none'

export function roundAvailability(progression: Pick<Progression, 'openRound' | 'practice'>, now: number = Date.now()): RoundAvailability {
  let step = nextStep(progression, now)
  if (step.kind === 'resume' || step.kind === 'finished') return 'available'
  // An expired round is closed by the next start: what matters is whether one can be started.
  if (step.kind === 'expired') step = practiceStep(progression.practice)
  if (step.kind === 'wait') return 'limit'
  return step.kind === 'out-of-practice' ? 'none' : 'available'
}
