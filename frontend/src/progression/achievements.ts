import type { Achievement, AchievementId } from '../api/types.ts'

/**
 * The achievements the screens show. Certificates have no assessment yet (docs/progression.md,
 * Not yet built), so the one achievement only a certificate can earn is left out rather than
 * shown locked behind something nobody can do.
 */
export function shownAchievements(achievements: readonly Achievement[]): Achievement[] {
  return achievements.filter((achievement) => achievement.id !== 'certificate_earned' || achievement.earned)
}

/**
 * Hidden until earned: the API sends one only once it is earned, its locked art never shows its
 * glyph, and finding one is a bigger moment (a refraction) than earning a visible one. The one
 * place this is said: the badge art, the shelf and the round summary all read it.
 */
const HIDDEN: ReadonlySet<string> = new Set<AchievementId>(['comeback'])

/**
 * Being retired: the three day streaks count days, not skill (the reward feel proposal, section
 * 4.2). They stay on the shelf, drawn plainly, and are never featured: not on Home, and never the
 * summary's reveal when anything else was earned with them.
 */
const RETIRING: ReadonlySet<string> = new Set<AchievementId>(['steady', 'week', 'month'])

export function isHidden(achievement: { readonly id: string }): boolean {
  return HIDDEN.has(achievement.id)
}

export function isRetiring(achievement: { readonly id: string }): boolean {
  return RETIRING.has(achievement.id)
}

/** Whether an achievement may be featured (Home's highlights, the summary's reveal): every one but those being retired. */
export function featured(achievement: { readonly id: string }): boolean {
  return !isRetiring(achievement)
}
