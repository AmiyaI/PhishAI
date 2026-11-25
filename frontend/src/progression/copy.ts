// The words the progression screens use for the API's states, in one place so the home
// screen, the round summary and the progress page say the same thing the same way. Plain,
// short and calm (docs/design-rules.md, copy rules): no exclamation marks, nothing that
// shames a miss.
import { REVIEW_XP, ROUND_ABOUT_MINUTES, ROUND_ITEMS, ROUND_MINUTES } from './rules.ts'
import type { Calibration, CalibrationBias, ProgressionStreak, RoundStatus, RoundSummary, StreakStatus } from '../api/types.ts'

function days(count: number): string {
  return count === 1 ? '1 day' : `${String(count)} days`
}

/** "4 day streak", the adjective form. */
function streakOf(count: number): string {
  return `${String(count)} day streak`
}

/** The streak on the home screen: where it stands today and what keeps it. */
export function streakStatusLine(streak: ProgressionStreak): string {
  const lines: Record<StreakStatus, string> = {
    not_started: 'Finish a round to start a streak.',
    done_today: 'Today counts. Come back tomorrow to keep it going.',
    due_today: `Finish a round today to keep your ${streakOf(streak.days)}.`,
    freeze_pending: `You missed a day. Finish a round today and your weekly freeze keeps your ${streakOf(streak.days)}.`,
    paused: 'Your streak paused. Finish a round to start a new one.',
  }
  return lines[streak.status]
}

/** The weekly freeze, described plainly. */
export function freezeLine(streak: ProgressionStreak): string {
  return streak.freezeAvailableThisWeek
    ? 'Your freeze for this week is ready. It covers one missed day on its own.'
    : 'This week’s freeze is used. You get a new one on Monday.'
}

const DATE = new Intl.DateTimeFormat('en-US', { weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC' })

/** A local date from the API (YYYY-MM-DD) as words, read as the calendar date it names. */
export function formatDay(date: string): string {
  return DATE.format(new Date(`${date}T00:00:00Z`))
}

/** What the round did to the streak, for the round summary. */
export function streakChangeLine(streak: RoundSummary['streak']): string {
  switch (streak.change) {
    case 'extended':
      return streak.days === 1 ? 'Your streak starts today.' : `Day ${String(streak.days)} of your streak.`
    case 'freeze_used':
      return streak.frozenDay
        ? `Your weekly freeze covered ${formatDay(streak.frozenDay)}, so your streak goes on. Day ${String(streak.days)}.`
        : `Your weekly freeze covered a missed day, so your streak goes on. Day ${String(streak.days)}.`
    case 'reset':
      return streak.longest > 1
        ? `A new streak starts today. Your longest so far is ${days(streak.longest)}.`
        : 'A new streak starts today.'
    case 'already_counted':
      return `Today already counts toward your streak. Day ${String(streak.days)}.`
    case 'not_counted':
      return 'This round did not count toward your streak.'
  }
}

/** Why a round earned no round bonus or streak day, or null for a round that counts. */
export function roundStatusNote(status: RoundStatus): string | null {
  switch (status) {
    case 'counts':
      return null
    case 'too_few_fresh':
      return 'Some of these messages were ones you had seen before, so this round earned XP for its answers but no round bonus or streak day.'
    case 'too_small':
      return 'This round was too short to count, so it earned XP for its answers but no round bonus or streak day.'
    case 'abandoned':
      return 'This round closed before every message was answered. Your answers kept their XP, but the round earned no bonus or streak day.'
  }
}

/** One plain sentence on how the learner's calls lean, or how to see it. */
export function calibrationLine(calibration: Calibration): string {
  if (!calibration.bias) return 'Answer both phishing and real messages to see how your calls lean.'
  const lines: Record<CalibrationBias, string> = {
    cautious: 'You lean cautious: you flag real messages as phishing more often than you miss phishing.',
    balanced: 'You are balanced: you catch phishing without flagging many real messages.',
    trusting: 'You lean trusting: more phishing gets past you than real messages get flagged.',
  }
  return lines[calibration.bias]
}

export const BIAS_LABELS: Record<CalibrationBias, string> = {
  cautious: 'Cautious',
  balanced: 'Balanced',
  trusting: 'Trusting',
}

/** Right answers out of answered ones, from the calibration counts. */
export function score(calibration: Calibration): { right: number; answered: number } {
  const right = calibration.hits + calibration.correctRejections
  return { right, answered: right + calibration.misses + calibration.falseAlarms }
}

/** A share as a whole percent, or null when there is nothing to divide. */
export function percent(part: number, whole: number): number | null {
  return whole === 0 ? null : Math.round((part / whole) * 100)
}

/** What a right review earns, for the review list and Home. `subject` is what earns it ("Each right answer"). */
export function reviewXpLine(xpLeft: number, subject: string): string {
  return xpLeft > 0
    ? `${subject} earns ${String(REVIEW_XP)} XP, for ${String(xpLeft)} more today.`
    : 'You have earned today’s review XP. Reviewing still helps it stick.'
}

/** How long a round is, in items and time. */
export function roundLengthLine(): string {
  return `${String(ROUND_ITEMS)} messages you have not seen before, about ${String(ROUND_ABOUT_MINUTES)} minutes.`
}

/** When a round closes. */
export function roundClosesLine(): string {
  return `Rounds close ${String(ROUND_MINUTES)} minutes after they start.`
}
