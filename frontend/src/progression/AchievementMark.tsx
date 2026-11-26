import {
  CalendarCheckIcon,
  CalendarDotsIcon,
  CalendarStarIcon,
  EyeIcon,
  FishSimpleIcon,
  MagnifyingGlassIcon,
  PasswordIcon,
  ScalesIcon,
  SealCheckIcon,
  StackIcon,
  TargetIcon,
  TimerIcon,
  TrendUpIcon,
  AtIcon,
  MedalIcon,
  type Icon,
} from '@phosphor-icons/react'
import type { Achievement, AchievementId } from '../api/types.ts'

/** One plain mark per achievement, the same set everywhere. Keyed by the contract's closed enum. */
const ICONS: Record<AchievementId, Icon> = {
  first_catch: FishSimpleIcon,
  clean_round: SealCheckIcon,
  steady: CalendarCheckIcon,
  week: CalendarDotsIcon,
  month: CalendarStarIcon,
  level_head: ScalesIcon,
  no_overreach: TargetIcon,
  triple_channel: StackIcon,
  domain_eye: EyeIcon,
  cool_under_pressure: TimerIcon,
  credential_guard: PasswordIcon,
  sender_check: AtIcon,
  comeback: TrendUpIcon,
  reporter: MagnifyingGlassIcon,
  certificate_earned: MedalIcon,
}

/** An achievement's mark: filled in the accent once earned, a muted outline before. */
export function AchievementMark({ achievement, size = 24 }: { achievement: Achievement; size?: number }) {
  const Mark = ICONS[achievement.id]
  return (
    <span
      aria-hidden
      className={`grid size-10 shrink-0 place-items-center rounded-full ${achievement.earned ? 'bg-accent text-on-accent' : 'bg-surface-3 text-ink-muted'}`}
    >
      <Mark size={size - 4} weight={achievement.earned ? 'fill' : 'regular'} />
    </span>
  )
}
