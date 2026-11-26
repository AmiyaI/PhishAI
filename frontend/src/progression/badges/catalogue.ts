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
  /** Hidden until earned: its locked silhouette never shows the glyph. */
  readonly hidden?: boolean
  /**
   * Drawn plainly: no cast light, and never featured. The three streak achievements, which
   * count days and will be retired.
   */
  readonly plain?: boolean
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
  comeback: { group: 'mastery', glyph: TrendUpIcon, hidden: true },
  triple_channel: { group: 'discovery', glyph: StackIcon },
  reporter: { group: 'discovery', glyph: MagnifyingGlassIcon },
  certificate_earned: { group: 'discovery', glyph: ScrollIcon },
  steady: { group: 'consistency', glyph: CalendarCheckIcon, plain: true },
  week: { group: 'consistency', glyph: CalendarDotsIcon, plain: true },
  month: { group: 'consistency', glyph: CalendarStarIcon, plain: true },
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

/** Whether a badge may be featured (the Home card's highlights): every one but the plain ones. */
export function featured(achievement: { readonly id: string }): boolean {
  return badgeFor(achievement.id)?.plain !== true
}

/**
 * The shelf: achievements grouped in the groups' order, earned ones first within a group and
 * otherwise in the order the API sends them (the catalogue's), so a place never reshuffles as
 * more are earned. Ids this build does not know form a last group of their own.
 */
export function shelfOf<T extends { readonly id: string; readonly earned: boolean }>(achievements: readonly T[]): { group: BadgeGroup | 'other'; items: T[] }[] {
  const groups: (BadgeGroup | 'other')[] = [...BADGE_GROUPS, 'other']
  return groups
    .map((group) => {
      const inGroup = achievements.filter((achievement) => (badgeFor(achievement.id)?.group ?? 'other') === group)
      return { group, items: [...inGroup.filter((item) => item.earned), ...inGroup.filter((item) => !item.earned)] }
    })
    .filter((entry) => entry.items.length > 0)
}

/** How many hidden achievements the learner has not found yet: hidden ones arrive only once earned. */
export function hiddenRemaining(achievements: readonly { readonly id: string }[]): number {
  const present = new Set<string>(achievements.map((achievement) => achievement.id))
  return (Object.keys(BADGES) as AchievementId[]).filter((id) => BADGES[id].hidden === true && !present.has(id)).length
}
