import type { TeamRole } from '../../api/types.ts'

/** What a person is to their team: their role, or nothing once they are out of it. */
export type Place = TeamRole | 'none'

/**
 * What the action that leads to a page tells it, in the route's state: the sentence to show, whether it is good news,
 * and the reader's place in the team after it, when the action changed that. With `place` the team pages know that
 * a smaller part in the team is what the reader asked for, not something others did meanwhile.
 */
export type Arrival = { notice: string; tone?: 'success' | 'note'; place?: Place }

export function readArrival(state: unknown): Arrival | null {
  if (typeof state !== 'object' || state === null || !('notice' in state) || typeof state.notice !== 'string') return null
  const tone = 'tone' in state && state.tone === 'note' ? 'note' : 'success'
  const place = 'place' in state && isPlace(state.place) ? state.place : undefined
  return { notice: state.notice, tone, ...(place ? { place } : {}) }
}

const RANK: Record<Place, number> = { none: 0, member: 1, manager: 2, owner: 3 }

function isPlace(value: unknown): value is Place {
  return typeof value === 'string' && value in RANK
}

/** What to tell somebody whose part in the team was made smaller by someone else, or null when it was not. */
export function lostPlace(team: string, before: Place, now: Place): string | null {
  if (RANK[now] >= RANK[before]) return null
  const lost = now === 'none' ? `You are no longer in ${team}.` : before === 'owner' ? `You do not own ${team} any more.` : `You are not a manager of ${team} any more.`
  return `${lost} Anything you were still changing was not saved.`
}
