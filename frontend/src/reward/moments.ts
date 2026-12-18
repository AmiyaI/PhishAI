/**
 * Which reward moment each screen of a round plays, and what it says. Pure functions of what the
 * API returned: the server grades every answer and pays every XP point (docs/progression.md);
 * this only decides how big the response to it is, on the ladder (ladder.ts), and the words.
 *
 * In-a-row runs are counted here, from this round's answers only: they pay nothing, store
 * nothing and start again with every round, so there is nothing to lose and nothing to protect.
 * A miss simply ends the run; nothing says so.
 */
import type { Achievement, Round, RoundAnswerResult, RoundSummary } from '../api/types.ts'
import { featured, isHidden } from '../progression/achievements.ts'
import { formatAward, levelsGainedLine, levelStart, levelStep, MAX_LEVEL, TITLE_BANDS, titleFor } from '../progression/levels.ts'
import { HARD_DIFFICULTY, ROUND_ITEMS } from '../progression/rules.ts'
import { capped, GLINTS_PER_ROUND, higher, MID_ROUND_CEILING, playOnce, type Candidate, type Step } from './ladder.ts'

/** Runs of first answers right in a row that earn a moment. A round has 8 items, so 8 is a clean round. */
export const RUN_MARKS: readonly number[] = [3, 5, 8]

/** In the hardest tier. Undefined (not told yet) is not hard. */
export function isHard(difficulty: number | undefined): boolean {
  return difficulty !== undefined && difficulty >= HARD_DIFFICULTY
}

/**
 * How hard an item was, told only once it is answered: its answer carries it (contract 1.9.0); an
 * API before that sent it on the item, which is read then. Undefined before the answer, whatever
 * the item carries, so nothing shown before an answer says how hard it is (docs/progression.md,
 * Rounds: nothing seen before answering tells the answer).
 */
export function answeredDifficulty(item: { scenario: { difficulty?: number }; result?: { difficulty?: number } }): number | undefined {
  if (!item.result) return undefined
  return item.result.difficulty ?? item.scenario.difficulty
}

/** First answers right in a row, ending at `index`, counted from the round's first item. 0 when that answer was wrong or is not in. */
export function runAt(round: Round, index: number): number {
  let run = 0
  for (let at = 0; at <= index; at++) {
    const result = round.items[at]?.result
    if (!result) return 0
    run = result.correct ? run + 1 : 0
  }
  return run
}

/** "3 in a row": a label, no sentence. */
export function runLabel(run: number): string {
  return `${String(run)} in a row`
}

/** "Hard one. You caught it.", or for a real message rightly trusted, "Hard one. You were right to trust it." */
export function hardLine(result: Pick<RoundAnswerResult, 'answer'>): string {
  return result.answer === 'phishing' ? 'Hard one. You caught it.' : 'Hard one. You were right to trust it.'
}

/**
 * What a miss on a hard item says, plain: a fact about the message, said once as a whole
 * sentence beside the outcome and never as a word of its own ("Hard." after "Not quite." would
 * read as a judgement of the learner stacked on the miss). It earns no light and no sound.
 */
export const HARD_MISS_LINE = 'This was one of the harder ones.'

export type AnswerMoment = {
  /** The one step this answer's screen plays. */
  step: Step
  correct: boolean
  xp: number
  /** A right answer on a hard item. */
  hardCatch: boolean
  /** First answers right in a row up to this one (0 after a miss). */
  run: number
  /** The run mark this answer reached (3, 5 or 8), or null. */
  mark: number | null
  /** "Hard one. You caught it.", led with under the outcome, or null. */
  hard: string | null
  /** `HARD_MISS_LINE`, under the outcome of a miss on a hard item, or null. */
  hardMiss: string | null
  /** "3 in a row", beside the round bar's counter, or null. */
  runLine: string | null
  /** What the round's announcer says after the outcome (which the heading or the result panel says itself). */
  said: string
}

/**
 * The moment of every answered item, in the order they were answered. The round's Glint budget
 * is spent in that order: once three have played, a later hard catch or run mark keeps its words
 * and plays a Tick. Nothing mid round plays above a Glint; a level reached on an answer is one
 * line, and its moment waits for the summary.
 */
export function answerMoments(round: Round): (AnswerMoment | null)[] {
  let glints = 0
  const total = round.items.length
  let answered = 0
  return round.items.map((item, index) => {
    const result = item.result
    if (!result) return null
    answered += 1
    const run = runAt(round, index)
    const mark = result.correct && RUN_MARKS.includes(run) ? run : null
    const hardCatch = result.correct && isHard(answeredDifficulty(item))
    const hard = hardCatch ? hardLine(result) : null
    const hardMiss = !result.correct && isHard(answeredDifficulty(item)) ? HARD_MISS_LINE : null
    const runLine = mark !== null ? runLabel(mark) : null
    const candidates: Candidate[] = []
    if (hard) candidates.push({ step: 'glint', line: hard })
    if (runLine) candidates.push({ step: 'glint', line: runLine })
    const played = playOnce(candidates)
    let step: Step = result.correct ? capped(candidates.length > 0 ? played.step : 'tick', MID_ROUND_CEILING) : 'steady'
    if (step === 'glint') {
      if (glints < GLINTS_PER_ROUND) glints += 1
      else step = 'tick'
    }
    const gained = result.levelsGained && result.levelsGained.length > 0 ? levelsGainedLine(result.levelsGained) : null
    const said = [
      result.xpAwarded > 0 ? `${formatAward(result.xpAwarded)}.` : 'No XP for this one.',
      ...played.lines.map((line) => (line.endsWith('.') ? line : `${line}.`)),
      ...(hardMiss ? [hardMiss] : []),
      `${String(answered)} of ${String(total)} answered.`,
      ...(gained ? [`${gained} reached.`] : []),
    ].join(' ')
    return { step, correct: result.correct, xp: result.xpAwarded, hardCatch, run, mark, hard, hardMiss, runLine, said }
  })
}

/** Where the level bar starts and ends for this round, as fractions of a level. `wraps` when it fills, empties at a new level and fills again. */
export type LevelBarMotion = {
  from: number
  to: number
  wraps: boolean
  /** The level the round began at ("Level 3 · Observer"), shown until the bar hands over to the new one; null without a new level. */
  was: string | null
}

/**
 * The summary's earned light: a round that counted, with at least this many of its first answers
 * right out of a full round of ROUND_ITEMS (a shorter round needs the same share). Any other
 * finished round is Steady: the same information, calm, with a line about what comes next, and
 * no light. Something earned in it (a level, a title, an achievement) still plays its own moment.
 */
export const GLOW_MIN_RIGHT = 6

/** Whether a round's first answers earn the summary's light (GLOW_MIN_RIGHT of ROUND_ITEMS, or the same share of a shorter round). */
export function earnsLight(summary: Pick<RoundSummary, 'status' | 'calibration'>): boolean {
  const right = summary.calibration.hits + summary.calibration.correctRejections
  const answered = right + summary.calibration.misses + summary.calibration.falseAlarms
  return summary.status === 'counts' && answered > 0 && right * ROUND_ITEMS >= GLOW_MIN_RIGHT * answered
}

/** A level reached this round. A plain one is the level bar's own moment: it fills, glints and hands over to the new level. A new title also gets the reveal. */
export type LevelReached = { kind: 'level'; levels: string } | { kind: 'title'; levels: string; title: string }

/** What the summary reveals last, in its own card: a new title, or an achievement. A plain level is said by the level bar instead. */
export type Reveal =
  | { kind: 'title'; title: string; /** "Next title: Investigator, at level 8.", or null at the last title. */ next: string | null }
  | { kind: 'achievement'; achievement: Achievement; hidden: boolean }

export type SummaryMoment = {
  /** The one step the screen plays. */
  step: Step
  /** The panel's light: only a round that earned it (earnsLight). */
  light: boolean
  /** Every answer of a full round right. */
  clean: boolean
  bar: LevelBarMotion
  level: LevelReached | null
  reveal: Reveal | null
  /** Achievements earned besides the revealed one, listed in words below the panel (never played as well). The clean round's own achievement is the pill. */
  also: Achievement[]
  /** A Steady summary's line about what comes next; null when the round earned its light. */
  forward: string | null
  /** What the announcer says after the heading: each earned thing once, in the screen's words. */
  said: string
}

/** The fraction of the way through `level` at a total XP, by the ladder the site draws (levels.ts). */
function fractionAt(totalXp: number, level: number): number {
  if (level >= MAX_LEVEL) return 1
  return Math.min(1, Math.max(0, (totalXp - levelStart(level)) / levelStep(level)))
}

/**
 * The level bar's journey this round, from what the summary says: the level now, the levels
 * reached and the XP the round paid. Where it starts is the XP before the round on the ladder;
 * XP earned elsewhere meanwhile (a review in another tab) only moves where the animation starts.
 */
export function levelBarMotion(summary: Pick<RoundSummary, 'level' | 'levelsGained' | 'totalXp' | 'xp'>): LevelBarMotion {
  const to = summary.level.fraction
  const before = Math.max(0, summary.totalXp - summary.xp.total)
  const first = summary.levelsGained[0]
  if (first === undefined) return { from: Math.min(to, fractionAt(before, summary.level.level)), to, wraps: false, was: null }
  return { from: fractionAt(before, first - 1), to, wraps: true, was: `Level ${String(first - 1)} · ${titleFor(first - 1)}` }
}

/** "Next title: Investigator, at level 8.", or null at the last title. */
export function nextTitleLine(level: number): string | null {
  const next = TITLE_BANDS.find((band) => band.from > level)
  return next ? `Next title: ${next.title}, at level ${String(next.from)}.` : null
}

/** A Steady summary's line about what comes next. */
export function forwardLine(summary: Pick<RoundSummary, 'calibration'>): string {
  return summary.calibration.misses + summary.calibration.falseAlarms > 0 ? 'The ones you missed are in Review, with their warning signs marked.' : 'The next round brings new messages.'
}

/**
 * The summary's one moment. A round that earned its light glows (earnsLight); any other is
 * Steady. A level reached plays at Glow whatever the score, as the level bar's own moment; a new
 * title, or a hidden achievement found, refracts. The biggest of a title and the achievements is
 * revealed last in a card, and the rest are listed in words. Each earned thing is said once, on
 * screen and by the announcer. A streak is not a reward moment: it counts days, not skill.
 */
export function summaryMoment(summary: RoundSummary, itemCount: number): SummaryMoment {
  const right = summary.calibration.hits + summary.calibration.correctRejections
  const answered = right + summary.calibration.misses + summary.calibration.falseAlarms
  const clean = summary.status === 'counts' && answered === itemCount && right === itemCount
  const light = earnsLight(summary)
  const levels = levelsGainedLine(summary.levelsGained)
  const first = summary.levelsGained[0]
  const newTitle = first !== undefined && titleFor(first - 1) !== summary.level.title ? summary.level.title : null
  const level: LevelReached | null = levels === null ? null : newTitle ? { kind: 'title', levels, title: newTitle } : { kind: 'level', levels }

  // The clean round's own achievement is the clean round pill: said once, there.
  const achievements = summary.achievementsEarned.filter((achievement) => !(clean && achievement.id === 'clean_round'))
  // The reveal: a hidden one found, else one that may be featured (never a day streak being retired while anything else was earned), else the first.
  const top = achievements.find(isHidden) ?? achievements.find(featured) ?? achievements[0]
  const reveal: Reveal | null = level?.kind === 'title' ? { kind: 'title', title: level.title, next: nextTitleLine(summary.level.level) } : top ? { kind: 'achievement', achievement: top, hidden: isHidden(top) } : null
  const also = achievements.filter((achievement) => reveal?.kind !== 'achievement' || achievement !== reveal.achievement)

  // One step per screen: the highest of the round's own and each thing earned in it.
  const steps: Step[] = [light ? 'glow' : 'steady']
  if (level) steps.push(level.kind === 'title' ? 'refraction' : 'glow')
  // Achievements that are hidden until found play a step higher than the visible ones.
  for (const achievement of achievements) steps.push(isHidden(achievement) ? 'refraction' : 'glow')
  const step = steps.reduce(higher)

  const forward = light ? null : forwardLine(summary)
  const said = [
    `${String(right)} of ${String(answered === 0 ? itemCount : answered)} right, ${formatAward(summary.xp.total)} earned this round.`,
    ...(clean ? ['Clean round.'] : []),
    ...(level ? [`${level.levels} reached.`] : []),
    ...(level?.kind === 'title' ? [`New title: ${level.title}.`] : []),
    ...(reveal?.kind === 'achievement' ? [`Achievement earned: ${reveal.achievement.name}.`] : []),
    ...also.map((achievement) => `Achievement earned: ${achievement.name}.`),
    ...(forward ? [forward] : []),
  ].join(' ')
  return { step, light, clean, bar: levelBarMotion(summary), level, reveal, also, forward, said }
}
