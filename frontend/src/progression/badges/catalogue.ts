// What the badge art draws for each achievement: its group (which sets the shape), its glyph,
// and how it is treated. Keyed by the contract's closed enum, so a new achievement id without
// art fails the type check; an id this build does not know at run time gets the generic ring
// (badgeFor). Tiers are named for what light does in a prism, never for medal metals.
import {
  AtIcon,
  CalendarCheckIcon,
  CalendarDotsIcon,
  CalendarStarIcon,
  ScrollIcon,
  ChecksIcon,
  FishSimpleIcon,
  GlobeIcon,
  TimerIcon,
  KeyIcon,
  MagnifyingGlassIcon,
  ScalesIcon,
  StackIcon,
  TargetIcon,
  TrendUpIcon,
  type Icon,
} from '@phosphor-icons/react'
import type { AchievementId } from '../../api/types.ts'
import { isHidden, isRetiring } from '../achievements.ts'

/** The four groups, each with its own shape (shapes.ts). */
export const BADGE_GROUPS = ['skill', 'mastery', 'discovery', 'consistency'] as const
export type BadgeGroup = (typeof BADGE_GROUPS)[number]

/** Each group's heading and the one line under it on the shelf. */
export const GROUP_COPY: Readonly<Record<BadgeGroup, { readonly title: string; readonly line: string }>> = {
  skill: { title: 'Skill', line: 'Shown inside your rounds.' },
  mastery: { title: 'Mastery', line: 'Red flags you now spot reliably.' },
  discovery: { title: 'Discovery', line: 'Across channels, tools and assessments.' },
  consistency: { title: 'Consistency', line: 'Kept up over time.' },
}

export type BadgeSpec = {
  readonly group: BadgeGroup
  readonly glyph: Icon
}

/** Every achievement the contract names today, mapped to its art. One table, one place. */
export const BADGES: Readonly<Record<AchievementId, BadgeSpec>> = {
  first_catch: { group: 'skill', glyph: FishSimpleIcon },
  clean_round: { group: 'skill', glyph: ChecksIcon },
  level_head: { group: 'skill', glyph: ScalesIcon },
  no_overreach: { group: 'skill', glyph: TargetIcon },
  domain_eye: { group: 'mastery', glyph: GlobeIcon },
  cool_under_pressure: { group: 'mastery', glyph: TimerIcon },
  credential_guard: { group: 'mastery', glyph: KeyIcon },
  sender_check: { group: 'mastery', glyph: AtIcon },
  comeback: { group: 'mastery', glyph: TrendUpIcon },
  triple_channel: { group: 'discovery', glyph: StackIcon },
  reporter: { group: 'discovery', glyph: MagnifyingGlassIcon },
  certificate_earned: { group: 'discovery', glyph: ScrollIcon },
  steady: { group: 'consistency', glyph: CalendarCheckIcon },
  week: { group: 'consistency', glyph: CalendarDotsIcon },
  month: { group: 'consistency', glyph: CalendarStarIcon },
}

/** The art for an id, or null for one this build does not know (drawn as the generic ring). */
export function badgeFor(id: string): BadgeSpec | null {
  return Object.hasOwn(BADGES, id) ? BADGES[id as AchievementId] : null
}

/** The three tier materials, in order. Today's achievements are all single tier, so they draw Clear. */
export const TIERS = ['clear', 'prism', 'spectrum'] as const
export type Tier = (typeof TIERS)[number]
export const TIER_NAMES: Readonly<Record<Tier, string>> = { clear: 'Clear', prism: 'Prism', spectrum: 'Spectrum' }

/** The tier material for tier `n` (1 to 3) of an achievement. */
export function tierOf(n: number): Tier {
  return TIERS[Math.min(Math.max(Math.round(n), 1), TIERS.length) - 1] ?? 'clear'
}

/** "Tier 2 of 3", so a tier is never said by colour alone; nothing for a single tier achievement. */
export function tierLine(tier: number, count: number): string | null {
  return count > 1 ? `Tier ${String(tier)} of ${String(count)}, ${TIER_NAMES[tierOf(tier)]}` : null
}

/** An achievement's group, or 'other' for an id this build does not know (shelved last). */
function groupOf(achievement: { readonly id: string }): BadgeGroup | 'other' {
  return badgeFor(achievement.id)?.group ?? 'other'
}

const GROUP_ORDER: readonly (BadgeGroup | 'other')[] = [...BADGE_GROUPS, 'other']

/**
 * The earned ones, as the shelf's trophies: by group in the groups' order, and within a group in
 * the order the API sends them (the catalogue's), so a trophy's place never reshuffles; the day
 * streaks being retired come last, after everything that shows a skill.
 */
export function trophiesOf<T extends { readonly id: string; readonly earned: boolean }>(achievements: readonly T[]): T[] {
  const earned = achievements.filter((achievement) => achievement.earned)
  const rank = (achievement: T) => (isRetiring(achievement) ? GROUP_ORDER.length : GROUP_ORDER.indexOf(groupOf(achievement)))
  return earned.map((achievement, index) => ({ achievement, index })).sort((a, b) => rank(a.achievement) - rank(b.achievement) || a.index - b.index).map((entry) => entry.achievement)
}

/** What is still to earn, grouped in the groups' order, each group in the API's order. Ids this build does not know form a last group of their own. */
export function toEarnOf<T extends { readonly id: string; readonly earned: boolean }>(achievements: readonly T[]): { group: BadgeGroup | 'other'; items: T[] }[] {
  const locked = achievements.filter((achievement) => !achievement.earned)
  return GROUP_ORDER.map((group) => ({ group, items: locked.filter((achievement) => groupOf(achievement) === group) })).filter((entry) => entry.items.length > 0)
}

/** How many hidden achievements the learner has not found yet: hidden ones arrive only once earned. */
export function hiddenRemaining(achievements: readonly { readonly id: string }[]): number {
  const present = new Set<string>(achievements.map((achievement) => achievement.id))
  return (Object.keys(BADGES) as AchievementId[]).filter((id) => isHidden({ id }) && !present.has(id)).length
}
