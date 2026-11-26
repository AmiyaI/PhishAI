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
import { formatAward, levelsGainedLine, levelStart, levelStep, MAX_LEVEL, titleFor } from '../progression/levels.ts'
import { HARD_DIFFICULTY } from '../progression/rules.ts'
import { capped, GLINTS_PER_ROUND, MID_ROUND_CEILING, playOnce, type Candidate, type Step } from './ladder.ts'

/** Runs of first answers right in a row that earn a moment. A round has 8 items, so 8 is a clean round. */
export const RUN_MARKS: readonly number[] = [3, 5, 8]

export function isHard(scenario: { difficulty: number }): boolean {
  return scenario.difficulty >= HARD_DIFFICULTY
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
    const hardCatch = result.correct && isHard(item.scenario)
    const hard = hardCatch ? hardLine(result) : null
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
      `${String(answered)} of ${String(total)} answered.`,
      ...(gained ? [`${gained} reached.`] : []),
    ].join(' ')
    return { step, correct: result.correct, xp: result.xpAwarded, hardCatch, run, mark, hard, runLine, said }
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

/** What the summary reveals last: the single biggest thing the round earned. */
export type Reveal =
  | { kind: 'title'; title: string; levels: string }
  | { kind: 'level'; levels: string }
  | { kind: 'achievement'; achievement: Achievement; hidden: boolean }

export type SummaryMoment = {
  step: Step
  /** Every answer of a full round right. */
  clean: boolean
  bar: LevelBarMotion
  reveal: Reveal | null
  /** Words for what else was earned, listed beside the reveal (never played as well). */
  also: string[]
  /** What the announcer says after the heading. */
  said: string
}

/** Achievements that are hidden until found play a step higher than the visible ones. */
const HIDDEN = new Set(['comeback'])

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

/**
 * The summary's one moment. A finished round glows; a level reached is part of that glow, and a
 * new title, or a hidden achievement found, refracts. The biggest thing is revealed last and the
 * rest are listed in words. A streak is not a reward moment: it counts days, not skill.
 */
export function summaryMoment(summary: RoundSummary, itemCount: number): SummaryMoment {
  const right = summary.calibration.hits + summary.calibration.correctRejections
  const answered = right + summary.calibration.misses + summary.calibration.falseAlarms
  const clean = summary.status === 'counts' && answered === itemCount && right === itemCount
  const levels = levelsGainedLine(summary.levelsGained)
  const first = summary.levelsGained[0]
  const newTitle = first !== undefined && titleFor(first - 1) !== summary.level.title ? summary.level.title : null

  const candidates: (Candidate & { reveal: Reveal })[] = []
  if (levels && newTitle) candidates.push({ step: 'refraction', line: `New title: ${newTitle}.`, reveal: { kind: 'title', title: newTitle, levels } })
  else if (levels) candidates.push({ step: 'glow', line: `${levels} reached.`, reveal: { kind: 'level', levels } })
  for (const achievement of summary.achievementsEarned) {
    const hidden = HIDDEN.has(achievement.id)
    candidates.push({
      step: hidden ? 'refraction' : 'glow',
      line: `Achievement earned: ${achievement.name}.`,
      reveal: { kind: 'achievement', achievement, hidden },
    })
  }
  const played = playOnce([{ step: 'glow', line: 'Round complete.' }, ...candidates])
  const top = candidates.find((candidate) => candidate.line === played.lines[0]) ?? candidates[0]
  const also = candidates.filter((candidate) => candidate !== top).map((candidate) => candidate.line)
  // A new title also reached a level: say the level with it.
  const topLines = top ? (top.reveal.kind === 'title' ? [`${top.reveal.levels} reached.`, top.line] : [top.line]) : []
  const said = [`${String(right)} of ${String(answered === 0 ? itemCount : answered)} right, ${formatAward(summary.xp.total)} earned this round.`, ...(clean ? ['Clean round.'] : []), ...topLines, ...also].join(' ')
  return { step: played.step, clean, bar: levelBarMotion(summary), reveal: top?.reveal ?? null, also, said }
}
