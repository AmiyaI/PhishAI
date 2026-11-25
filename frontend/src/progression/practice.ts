import type { OpenRound, Practice, Progression } from '../api/types.ts'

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
  | { kind: 'start' }
  /** New scenarios must be made first, and today's limits allow at least one. */
  | { kind: 'prepare'; itemsNeeded: number; fillsAvailable: number }
  /** New scenarios must be made first, and today's limits allow none. */
  | { kind: 'wait'; itemsNeeded: number }
  | { kind: 'out-of-practice' }

export function nextStep(progression: Pick<Progression, 'openRound' | 'practice'>): NextStep {
  const { openRound, practice } = progression
  if (openRound) return openRound.status === 'open' ? { kind: 'resume', round: openRound } : { kind: 'expired', round: openRound }
  return practiceStep(practice)
}

export function practiceStep(practice: Practice): Exclude<NextStep, { kind: 'resume' | 'expired' }> {
  switch (practice.status) {
    case 'ready':
      return { kind: 'start' }
    case 'preparing':
      return practice.fillsAvailable > 0
        ? { kind: 'prepare', itemsNeeded: practice.itemsNeeded, fillsAvailable: practice.fillsAvailable }
        : { kind: 'wait', itemsNeeded: practice.itemsNeeded }
    case 'out_of_practice':
      return { kind: 'out-of-practice' }
  }
}

/** A round lasts at most this long after it opens (docs/progression.md, Rounds). */
export const ROUND_MINUTES = 30
