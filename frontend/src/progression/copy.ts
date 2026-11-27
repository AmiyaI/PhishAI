// The words the progression screens use for the API's states, in one place so the home
// screen, the round summary and the progress page say the same thing the same way. Plain,
// short and calm (docs/design-rules.md, copy rules): no exclamation marks, nothing that
// shames a miss.
import type { RoundAvailability } from './practice.ts'
import { REVIEW_XP, ROUND_ABOUT_MINUTES, ROUND_ITEMS, ROUND_MINUTES } from './rules.ts'
import type { Calibration, CalibrationBias, ProgressionStreak, RoundStatus, RoundSummary, StreakStatus } from '../api/types.ts'

/**
 * A round answer whose outcome is unknown: the failure may have come after the server
 * recorded it. Answering again is safe, because a repeat returns the answer recorded first
 * (api/openapi.yaml, answerRoundItem).
 */
export const ROUND_ANSWER_UNCONFIRMED = 'PhishAI could not confirm your answer. Answer again: if it was recorded, that answer is kept.'

/**
 * A review answer whose outcome is unknown. The site sends no attempt number for a review
 * (api/client.ts, answerReviewItem), so the API takes a retry as the next attempt
 * (api/openapi.yaml, answerReviewItem): once a right answer is recorded, every repeat
 * returns it, but after a recorded wrong answer the retry is graded as another try. The
 * words say exactly that (ReviewPage.test.tsx); numbered review attempts, which would let a
 * retry replay a wrong answer too, are the scoring screens' change.
 */
export const REVIEW_ANSWER_UNCONFIRMED =
  'PhishAI could not confirm your answer. Answer again: if a right answer was recorded, it is kept, and if a wrong one was, your new answer counts as another try.'

function days(count: number): string {
  return count === 1 ? '1 day' : `${String(count)} days`
}

/** "4 day streak", the adjective form. */
function streakOf(count: number): string {
  return `${String(count)} day streak`
}

/**
 * The streak on the home screen: where it stands today and what keeps it. A streak counts
 * one finished round a day, so when no round can be played today (the limit for writing new
 * messages is used up, or every message has been met) the line says that plainly and asks
 * for nothing.
 */
export function streakStatusLine(streak: ProgressionStreak, availability: RoundAvailability = 'available'): string {
  if (availability !== 'available' && streak.status !== 'done_today' && streak.status !== 'not_started') {
    const why = availability === 'limit' ? 'No round can be started today.' : 'No new round is available right now.'
    const held = streak.status === 'paused' ? 'Your streak is paused.' : `You have a ${streakOf(streak.days)}.`
    return `${held} A streak counts one finished round a day. ${why}`
  }
  const lines: Record<StreakStatus, string> = {
    not_started: availability === 'available' ? 'Finish a round to start a streak.' : 'A streak counts one finished round a day. No round is available right now.',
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

/**
 * One plain sentence on which way the learner's mistakes tilt, or how to see it. It says only
 * what the lean means, never how accurate the learner is: a learner who catches half the
 * phishing and clears half the real messages leans balanced and is not doing well.
 */
export function calibrationLine(calibration: Calibration): string {
  if (!calibration.bias) {
    // A round can hold only one kind (each place is a fair coin), so a learner cannot choose to answer both: say what has been seen, not what to do.
    const phishing = calibration.hits + calibration.misses
    const real = calibration.correctRejections + calibration.falseAlarms
    if (phishing > 0 && real === 0) return 'Your recent answers are all to phishing messages. Your lean shows once they include some real messages too.'
    if (real > 0 && phishing === 0) return 'Your recent answers are all to real messages. Your lean shows once they include some phishing messages too.'
    if (phishing === 0 && real === 0) return 'Your lean shows once you have answered both phishing and real messages.'
    // Both kinds answered and still no lean (the API names one for recent answers once each kind was answered): never say a kind is missing.
    return 'Your lean is not available for these answers yet.'
  }
  const lines: Record<CalibrationBias, string> = {
    cautious: 'You lean cautious: you are more likely to flag a real message as phishing than to let phishing through.',
    balanced: 'You lean neither way: you flag real messages as phishing about as often as you let phishing through.',
    trusting: 'You lean trusting: you are more likely to let phishing through than to flag a real message as phishing.',
  }
  return lines[calibration.bias]
}

/** Answers of each kind a round needs before the API names its lean (`ROUND_BIAS_MIN_PER_KIND`, backend `domain/progression/rounds.py`). A learner's overall lean needs one of each. */
export const ROUND_BIAS_MIN_PER_KIND = 3

/**
 * What one round's counts say about its calls, for the round summary. A round's kinds are
 * coins, so it can hold one kind only, or few of one: it says which, from the counts and never
 * from the lean being absent. A round with no answers says nothing (null).
 */
export function roundCallsLine(calibration: Calibration): string | null {
  const phishing = calibration.hits + calibration.misses
  const real = calibration.correctRejections + calibration.falseAlarms
  if (phishing === 0 && real === 0) return null
  if (real === 0) return 'This round had only phishing messages, so it says nothing about how you treat real ones. Your lean builds across rounds, on Progress.'
  if (phishing === 0) return 'This round had only real messages, so it says nothing about how you treat phishing. Your lean builds across rounds, on Progress.'
  if (Math.min(phishing, real) < ROUND_BIAS_MIN_PER_KIND) {
    const few = phishing < real ? `${String(phishing)} phishing` : `${String(real)} real`
    return `A round names a lean only from at least ${String(ROUND_BIAS_MIN_PER_KIND)} messages of each kind, and this one had ${few}, so it names none. Your lean builds across rounds, on Progress.`
  }
  return calibrationLine(calibration)
}

/** The two rates the lean comes from, in words, or null before there is a pair of them. */
export function calibrationRatesLine(calibration: Calibration): string | null {
  const phishing = calibration.hits + calibration.misses
  const real = calibration.correctRejections + calibration.falseAlarms
  if (phishing === 0 || real === 0) return null
  const share = (part: number, whole: number) => `${String(Math.round((part / whole) * 100))}%`
  return `Phishing caught: ${String(calibration.hits)} of ${String(phishing)} (${share(calibration.hits, phishing)}). Real messages flagged as phishing: ${String(calibration.falseAlarms)} of ${String(real)} (${share(calibration.falseAlarms, real)}).`
}

/** How many answers the lean is drawn from (the API counts the recent ones), for "Based on your last N answers". */
export function calibrationSample(calibration: Calibration): number {
  return calibration.hits + calibration.misses + calibration.falseAlarms + calibration.correctRejections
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

/**
 * What else earns XP today, said only where it is true: reviews while there are messages to
 * review and review XP is left, the analyzer while its XP is left. Null when neither is.
 */
export function otherXpLine({ reviewItems, reviewXpLeft, analysisXpLeft }: { reviewItems: number; reviewXpLeft: number; analysisXpLeft: number }): string | null {
  const reviews = reviewItems > 0 && reviewXpLeft > 0
  const analyzer = analysisXpLeft > 0
  if (reviews && analyzer) return 'Reviews and the analyzer still earn XP today.'
  if (reviews) return 'Reviews still earn XP today.'
  if (analyzer) return 'The analyzer still earns XP today.'
  return null
}
