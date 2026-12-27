import { openRoundEntry } from '../../progression/practice.ts'
import { useProgression } from '../../progression/queries.ts'

/**
 * Whether the learner answered a whole round and has not opened its results yet. The API writes a round into the
 * team's record when it closes the round, which opening the results does; it is dated by its last answer all the same.
 */
export function useUnseenRound(): boolean {
  const progression = useProgression()
  return progression.data !== undefined && openRoundEntry(progression.data).kind === 'finished'
}

export const UNSEEN_ROUND = 'You finished a round and have not opened its results yet. Your team sees it once you do, on the day you finished it.'
