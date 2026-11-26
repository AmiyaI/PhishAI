import type { Achievement } from '../api/types.ts'

/**
 * The achievements the screens show. Certificates have no assessment yet (docs/progression.md,
 * Not yet built), so the one achievement only a certificate can earn is left out rather than
 * shown locked behind something nobody can do.
 */
export function shownAchievements(achievements: readonly Achievement[]): Achievement[] {
  return achievements.filter((achievement) => achievement.id !== 'certificate_earned' || achievement.earned)
}
