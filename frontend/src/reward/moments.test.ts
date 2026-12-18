import { describe, expect, it } from 'vitest'
import type { Round, RoundSummary, Verdict } from '../api/types.ts'
import { levelStart } from '../progression/levels.ts'
import { HARD_DIFFICULTY } from '../progression/rules.ts'
import { PLANNED, achievement, levelAt, roundWith, summaryOf } from '../test/progression.ts'
import { GLINTS_PER_ROUND, rankOf } from './ladder.ts'
import { answerMoments, answeredDifficulty, earnsLight, GLOW_MIN_RIGHT, HARD_MISS_LINE, hardLine, isHard, levelBarMotion, nextTitleLine, runAt, summaryMoment } from './moments.ts'

const flip = (verdict: Verdict): Verdict => (verdict === 'phishing' ? 'legitimate' : 'phishing')

/** The test round with the given answers right (true) or wrong (false), in order; `hard` items at the hardest difficulty. */
function round(answers: readonly boolean[], hard: readonly number[] = []): Round {
  const items = PLANNED.map((planned, index) => (hard.includes(index) ? { ...planned, scenario: { ...planned.scenario, difficulty: 5 } } : planned))
  return roundWith({ items, answered: answers.length, verdicts: answers.map((right, index) => (right ? (items[index]?.answer ?? 'phishing') : flip(items[index]?.answer ?? 'phishing'))) })
}

describe('a hard item', () => {
  it('is one in the hardest tier, by the difficulty the API sends', () => {
    expect(isHard(HARD_DIFFICULTY)).toBe(true)
    expect(isHard(5)).toBe(true)
    expect(isHard(HARD_DIFFICULTY - 1)).toBe(false)
    expect(isHard(1)).toBe(false)
    expect(isHard(undefined)).toBe(false)
  })

  it('is told only once answered: from the answer, or from the item for an API before 1.9.0', () => {
    expect(answeredDifficulty({ scenario: { difficulty: 5 } })).toBeUndefined()
    expect(answeredDifficulty({ scenario: { difficulty: 5 }, result: {} })).toBe(5)
    expect(answeredDifficulty({ scenario: {}, result: { difficulty: 4 } })).toBe(4)
    expect(answeredDifficulty({ scenario: { difficulty: 1 }, result: { difficulty: 4 } })).toBe(4)
    expect(answeredDifficulty({ scenario: {}, result: {} })).toBeUndefined()
  })

  it('caught says so, in words that name what the learner did right', () => {
    expect(hardLine({ answer: 'phishing' })).toBe('Hard one. You caught it.')
    expect(hardLine({ answer: 'legitimate' })).toBe('Hard one. You were right to trust it.')
    const [first] = answerMoments(round([true], [0]))
    expect(first).toMatchObject({ step: 'glint', hardCatch: true, hard: 'Hard one. You caught it.' })
  })

  it('missed is a plain miss: no light, no hard line', () => {
    const [first] = answerMoments(round([false], [0]))
    expect(first).toMatchObject({ step: 'steady', hardCatch: false, hard: null, xp: 0 })
  })

  it('a miss on a hard one says so once, kindly: a fact about the message, never a verdict beside the miss', () => {
    const [first] = answerMoments(round([false], [0]))
    expect(first?.hardMiss).toBe(HARD_MISS_LINE)
    expect(HARD_MISS_LINE).toBe('This was one of the harder ones.')
    // Said after the XP and before the count, whole sentences, so a reader never hears the miss and "Hard" as one run.
    expect(first?.said).toBe('No XP for this one. This was one of the harder ones. 1 of 8 answered.')
    expect(first?.said).not.toMatch(/Hard\.|Not quite\. Hard/)
    // Not on an easy miss, nor on any right answer.
    expect(answerMoments(round([false], []))[0]?.hardMiss).toBeNull()
    expect(answerMoments(round([true], [0]))[0]?.hardMiss).toBeNull()
  })
})

describe('in a row', () => {
  it('counts first answers right in a row in this round only, and a miss simply starts again', () => {
    const played = round([true, true, false, true, true, true])
    expect([0, 1, 2, 3, 4, 5].map((index) => runAt(played, index))).toEqual([1, 2, 0, 1, 2, 3])
    // Nothing past what is answered.
    expect(runAt(played, 6)).toBe(0)
  })

  it('marks 3, 5 and 8 only, with a label and no sentence', () => {
    const moments = answerMoments(round([true, true, true, true, true, true, true, true]))
    expect(moments.map((moment) => moment?.mark ?? null)).toEqual([null, null, 3, null, 5, null, null, 8])
    expect(moments.map((moment) => moment?.runLine ?? null).filter(Boolean)).toEqual(['3 in a row', '5 in a row', '8 in a row'])
    expect(moments.map((moment) => moment?.step)).toEqual(['tick', 'tick', 'glint', 'tick', 'glint', 'tick', 'tick', 'glint'])
  })

  it('never mentions a run that ended', () => {
    const moments = answerMoments(round([true, true, true, false]))
    expect(moments[3]).toMatchObject({ step: 'steady', run: 0, mark: null, runLine: null })
    expect(moments[3]?.said).not.toMatch(/row|run|lost|streak/i)
  })
})

describe('the ladder rules within a round', () => {
  it('play at most three glints in any round, whatever the answers and however many items are hard', () => {
    const allHard = [0, 1, 2, 3, 4, 5, 6, 7]
    for (let pattern = 0; pattern < 256; pattern++) {
      const answers = Array.from({ length: 8 }, (_, index) => (pattern & (1 << index)) !== 0)
      const moments = answerMoments(round(answers, allHard))
      expect(moments.filter((moment) => moment?.step === 'glint').length, pattern.toString(2)).toBeLessThanOrEqual(GLINTS_PER_ROUND)
    }
  })

  it('keep the words of a glint the budget could not play', () => {
    const moments = answerMoments(round([true, true, true, true, true], [0, 1, 3, 4]))
    // Hard catches at 1 and 2, then 3 in a row at 3 spend the budget; the hard catch at 4 and 5 in a row at 5 keep their lines.
    expect(moments.slice(0, 5).map((moment) => moment?.step)).toEqual(['glint', 'glint', 'glint', 'tick', 'tick'])
    expect(moments[3]?.hard).toBe('Hard one. You were right to trust it.')
    expect(moments[4]?.runLine).toBe('5 in a row')
  })

  it('play one step per answer, with every line said once', () => {
    const [, , third] = answerMoments(round([true, true, true], [2]))
    expect(third?.step).toBe('glint')
    expect(third?.said).toBe('+20 XP. Hard one. You caught it. 3 in a row. 3 of 8 answered.')
  })

  it('never play a step above a glint mid round: a level reached on an answer is one line, for the summary', () => {
    const played = round([true])
    const first = played.items[0]
    if (!first?.result) throw new Error('No result.')
    const leveled: Round = { ...played, items: [{ ...first, result: { ...first.result, level: levelAt(300), levelsGained: [4] } }, ...played.items.slice(1)] }
    const [moment] = answerMoments(leveled)
    expect(rankOf(moment?.step ?? 'spectrum')).toBeLessThanOrEqual(rankOf('glint'))
    expect(moment?.said).toBe('+10 XP. 1 of 8 answered. Level 4 reached.')
  })

  it('say the XP the API paid, never an amount of their own', () => {
    const played = round([true])
    const first = played.items[0]
    if (!first?.result) throw new Error('No result.')
    const paid: Round = { ...played, items: [{ ...first, result: { ...first.result, xpAwarded: 7 } }, ...played.items.slice(1)] }
    expect(answerMoments(paid)[0]).toMatchObject({ xp: 7, said: '+7 XP. 1 of 8 answered.' })
    const unpaid: Round = { ...played, items: [{ ...first, result: { ...first.result, xpAwarded: 0 } }, ...played.items.slice(1)] }
    expect(answerMoments(unpaid)[0]).toMatchObject({ step: 'tick', xp: 0, said: 'No XP for this one. 1 of 8 answered.' })
  })
})

describe('the round summary', () => {
  it('glows for a round that earned it, and the bar fills from where the round began', () => {
    const summary = summaryOf({ xpBefore: 180, earned: [] })
    const moment = summaryMoment(summary, 8)
    expect(moment.step).toBe('glow')
    expect(moment.light).toBe(true)
    expect(moment.forward).toBeNull()
    expect(moment.reveal).toBeNull()
    expect(moment.clean).toBe(true)
    expect(moment.bar.wraps).toBe(false)
    expect(moment.bar.to).toBe(summary.level.fraction)
    expect(moment.bar.from).toBeCloseTo((180 - levelStart(summary.level.level)) / (summary.level.xpForNextLevel ?? 1))
  })

  it('keeps its light for a round that counted with at least 6 of 8 first answers right', () => {
    expect(GLOW_MIN_RIGHT).toBe(6)
    for (const right of [0, 1, 2, 3, 4, 5, 6, 7, 8]) {
      const summary = summaryOf({ xpBefore: 180, right, earned: [] })
      expect(earnsLight(summary), String(right)).toBe(right >= GLOW_MIN_RIGHT)
      const moment = summaryMoment(summary, 8)
      expect(moment.light, String(right)).toBe(right >= GLOW_MIN_RIGHT)
      expect(moment.step, String(right)).toBe(right >= GLOW_MIN_RIGHT ? 'glow' : 'steady')
    }
  })

  it('gives a round that did not count no light, however many were right', () => {
    const moment = summaryMoment(summaryOf({ xpBefore: 180, status: 'too_few_fresh' }), 8)
    expect(moment).toMatchObject({ light: false, step: 'steady', forward: 'The next round brings new messages.' })
  })

  it('makes any other round Steady: the same information, calm, and a line about what comes next', () => {
    const summary = summaryOf({ xpBefore: 180, right: 3, earned: [] })
    const moment = summaryMoment(summary, 8)
    expect(moment).toMatchObject({ step: 'steady', light: false, clean: false, reveal: null, forward: 'The ones you missed are in Review, with their warning signs marked.' })
    expect(moment.said).toBe(`3 of 8 right, +${String(summary.xp.total)} XP earned this round. The ones you missed are in Review, with their warning signs marked.`)
  })

  it('still plays a level reached in a Steady round: the XP was earned', () => {
    // 3 right from 262 XP crosses 300, level 4.
    const summary = summaryOf({ xpBefore: 262, right: 3, earned: [] })
    expect(summary.levelsGained).toEqual([4])
    const moment = summaryMoment(summary, 8)
    expect(moment).toMatchObject({ step: 'glow', light: false, level: { kind: 'level', levels: 'Level 4' }, bar: { wraps: true } })
  })

  it('lets the level bar say a plain level: no card, and the level said once', () => {
    // 262 XP before; level 4 starts at 300, still an Observer.
    const summary = summaryOf({ xpBefore: 262, earned: ['clean_round'] })
    const moment = summaryMoment(summary, 8)
    expect(moment.step).toBe('glow')
    expect(moment.level).toEqual({ kind: 'level', levels: 'Level 4' })
    expect(moment.reveal).toBeNull()
    expect(moment.bar).toMatchObject({ wraps: true, to: summary.level.fraction })
    expect(moment.said).toBe(`8 of 8 right, +${String(summary.xp.total)} XP earned this round. Clean round. Level 4 reached.`)
    expect(moment.said.match(/Level 4/g)).toHaveLength(1)
  })

  it('says a clean round once: its pill, never its achievement as well', () => {
    const moment = summaryMoment(summaryOf({ xpBefore: 180, earned: ['first_catch', 'clean_round'] }), 8)
    expect(moment.clean).toBe(true)
    expect(moment.reveal).toMatchObject({ kind: 'achievement', achievement: achievement('first_catch') })
    expect(moment.also).toEqual([])
    expect(moment.said.match(/Clean round/g)).toHaveLength(1)
  })

  it('refracts for a new title, says the level and the title once each, and looks ahead to the next title', () => {
    // Level 5 starts at 500 and brings the title Analyst.
    const summary = summaryOf({ xpBefore: 430, earned: [] })
    expect(summary.levelsGained).toEqual([5])
    const moment = summaryMoment(summary, 8)
    expect(moment.step).toBe('refraction')
    expect(moment.level).toEqual({ kind: 'title', levels: 'Level 5', title: 'Analyst' })
    expect(moment.reveal).toEqual({ kind: 'title', title: 'Analyst', next: 'Next title: Investigator, at level 8.' })
    expect(moment.said).toBe(`8 of 8 right, +${String(summary.xp.total)} XP earned this round. Clean round. Level 5 reached. New title: Analyst.`)
    expect(nextTitleLine(20)).toBeNull()
  })

  it('reveals an achievement when no title came, refracts for a hidden one found, and lists the rest once', () => {
    const plain = summaryMoment(summaryOf({ xpBefore: 180, earned: ['first_catch'] }), 8)
    expect(plain).toMatchObject({ step: 'glow', reveal: { kind: 'achievement', hidden: false, achievement: achievement('first_catch') }, also: [] })
    const base = summaryOf({ xpBefore: 180, earned: ['first_catch'] })
    const hidden: RoundSummary = { ...base, achievementsEarned: [achievement('first_catch'), achievement('comeback')] }
    const found = summaryMoment(hidden, 8)
    expect(found.step).toBe('refraction')
    expect(found.reveal).toMatchObject({ kind: 'achievement', hidden: true })
    expect(found.also).toEqual([achievement('first_catch')])
    expect(found.said).toBe(`8 of 8 right, +${String(base.xp.total)} XP earned this round. Clean round. Achievement earned: Comeback. Achievement earned: First catch.`)
  })

  it('reveals a featured achievement before a day streak earned with it, and a streak only when it is all there is', () => {
    const base = summaryOf({ xpBefore: 180, earned: [] })
    // The catalogue's order puts Steady first; the reveal skips it for Level head and lists Steady once.
    const both = summaryMoment({ ...base, achievementsEarned: [achievement('steady'), achievement('level_head')] }, 8)
    expect(both.reveal).toMatchObject({ kind: 'achievement', hidden: false, achievement: achievement('level_head') })
    expect(both.also).toEqual([achievement('steady')])
    // A hidden one found still comes first, ahead of any featured one.
    const found = summaryMoment({ ...base, achievementsEarned: [achievement('steady'), achievement('level_head'), achievement('comeback')] }, 8)
    expect(found.reveal).toMatchObject({ kind: 'achievement', hidden: true, achievement: achievement('comeback') })
    // Streaks alone: the first is revealed.
    const streaks = summaryMoment({ ...base, achievementsEarned: [achievement('week'), achievement('steady')] }, 8)
    expect(streaks.reveal).toMatchObject({ kind: 'achievement', achievement: achievement('week') })
    expect(streaks.also).toEqual([achievement('steady')])
  })

  it('is not clean when anything was missed, or when the round did not count', () => {
    expect(summaryMoment(summaryOf({ right: 7, earned: [] }), 8).clean).toBe(false)
    expect(summaryMoment(summaryOf({ status: 'too_few_fresh' }), 8).clean).toBe(false)
  })

  it('never makes a streak a moment: it counts days, not skill', () => {
    const moment = summaryMoment(summaryOf({ xpBefore: 180, streak: { change: 'extended', days: 7, longest: 7, milestone: 7 }, earned: [] }), 8)
    expect(moment.step).toBe('glow')
    expect(moment.said).not.toMatch(/streak|day/i)
  })

  it('starts the bar at the start of the level when XP from elsewhere makes the round’s own start unknowable', () => {
    const summary = summaryOf({ xpBefore: 180, earned: [] })
    expect(levelBarMotion({ ...summary, xp: { ...summary.xp, total: summary.level.xpIntoLevel + 500 } }).from).toBe(0)
  })
})
