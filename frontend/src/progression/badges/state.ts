// A badge's state and progress, shared by the art (BadgeArt.tsx) and the words beside it.
import type { Achievement } from '../../api/types.ts'

export type BadgeState = 'locked' | 'progress' | 'earned'

export type BadgeProgress = { readonly current: number; readonly target: number }

/** The share of a goal done, from 0 to 1, or null when there is no goal to measure. */
export function progressShare(progress: BadgeProgress | undefined): number | null {
  if (!progress || !(progress.target > 0) || !Number.isFinite(progress.current)) return null
  return Math.min(Math.max(progress.current / progress.target, 0), 1)
}

/** The words for a state, always on screen beside the art: the art never says it alone. */
export function stateLabel(achievement: Pick<Achievement, 'earned'>): string {
  return achievement.earned ? 'Earned' : 'Not earned yet'
}
