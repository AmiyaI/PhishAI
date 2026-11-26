// Holds the site's copy of the progression rules to docs/progression.md, which states
// what the API implements (backend/src/phishai/domain/progression/). The site draws the
// level ladder from src/progression/levels.ts; if the rules change, this fails until the
// ladder does too.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { reviewXpLine, roundClosesLine, roundLengthLine } from '../src/progression/copy.ts'
import { MAX_LEVEL, levelStart, levelStep, titleFor } from '../src/progression/levels.ts'
import { HARD_DIFFICULTY, REVIEW_XP, ROUND_ITEMS, ROUND_MINUTES } from '../src/progression/rules.ts'
import { analysisWithXp } from '../src/test/fixtures.ts'
import { newLearner, reviewResult } from '../src/test/progression.ts'

const DOC = readFileSync(new URL('../../docs/progression.md', import.meta.url), 'utf8')

function section(heading: string): string {
  const start = DOC.indexOf(`## ${heading}`)
  const end = DOC.indexOf('\n## ', start + 1)
  return DOC.slice(start, end === -1 ? undefined : end)
}

/** The Levels table: level, starts at XP, step to next, title. */
function documentedLevels() {
  return [...section('Levels').matchAll(/^\| (\d+) \| ([\d,]+) \|\s*([\d,]*)\s*\| (\w+) \|$/gm)].map((row) => ({
    level: Number(row[1]),
    startsAt: Number(row[2]?.replace(/,/g, '')),
    step: row[3] ? Number(row[3].replace(/,/g, '')) : null,
    title: row[4] ?? '',
  }))
}

describe('the site and docs/progression.md', () => {
  it('draw the same level ladder, level by level', () => {
    const rows = documentedLevels()
    expect(rows).toHaveLength(MAX_LEVEL)
    for (const row of rows) {
      expect(levelStart(row.level), `level ${String(row.level)} start`).toBe(row.startsAt)
      if (row.step !== null) expect(levelStep(row.level), `level ${String(row.level)} step`).toBe(row.step)
      expect(titleFor(row.level), `level ${String(row.level)} title`).toBe(row.title)
    }
  })

  /** The numbers the document states, read from its tables and lists. */
  function documentedRules() {
    const xp = section('XP (')
    const rounds = section('Rounds (')
    const number = (text: string, pattern: RegExp): number => {
      const found = pattern.exec(text)?.[1]
      if (found === undefined) throw new Error(`docs/progression.md no longer matches ${String(pattern)}`)
      return Number(found)
    }
    return {
      reviewXp: number(xp, /Reviewing a past miss \| (\d+), for the first \d+ a day/),
      reviewPerDay: number(xp, /Reviewing a past miss \| \d+, for the first (\d+) a day/),
      analysisXp: number(xp, /Analyzing a real message \| (\d+), for the first \d+ a day/),
      analysisPerDay: number(xp, /Analyzing a real message \| \d+, for the first (\d+) a day/),
      roundItems: number(rounds, /- (\d+) items\./),
      roundMinutes: number(rounds, /its expiry \((\d+) elapsed minutes\s+later\)/),
      hardFrom: number(xp, /is tier 2, (\d+) and 5 are tier 3/),
    }
  }

  it('give the screens the review XP and round length the rules state', () => {
    const rules = documentedRules()
    expect(REVIEW_XP).toBe(rules.reviewXp)
    expect(ROUND_ITEMS).toBe(rules.roundItems)
    expect(ROUND_MINUTES).toBe(rules.roundMinutes)
    // The "Hard" tag and the hard catch are the hardest tier, as the rules fold difficulty into tiers.
    expect(HARD_DIFFICULTY).toBe(rules.hardFrom)
  })

  it('say those numbers in the copy the screens show', () => {
    const rules = documentedRules()
    // Review and Home (reviewXpLine), the round page and Home (roundLengthLine, roundClosesLine).
    expect(reviewXpLine(2, 'Each right answer')).toBe(`Each right answer earns ${String(rules.reviewXp)} XP, for 2 more today.`)
    expect(roundLengthLine()).toMatch(new RegExp(`^${String(rules.roundItems)} messages `))
    expect(roundClosesLine()).toBe(`Rounds close ${String(rules.roundMinutes)} minutes after they start.`)
  })

  it('keep the numbers the screens’ tests are built on equal to the rules', () => {
    const rules = documentedRules()
    // The analyzer shows the award the API reports; a brand new learner has every daily allowance left.
    expect(analysisWithXp.progression?.xpAwarded).toBe(rules.analysisXp)
    expect(newLearner.today).toEqual({ reviewXpLeft: rules.reviewPerDay, analysisXpLeft: rules.analysisPerDay })
    expect(reviewResult('call', 'phishing').xpAwarded).toBe(rules.reviewXp)
  })

  it('leave no screen typing a rule’s number into its own copy', () => {
    const screens = ['home/HomePage.tsx', 'review/ReviewPage.tsx', 'round/RoundPage.tsx', 'progress/ProgressPage.tsx', 'analyze/AnalyzePage.tsx']
    for (const file of screens) {
      const source = readFileSync(new URL(`../src/features/${file}`, import.meta.url), 'utf8')
      expect(source, file).not.toMatch(/\b\d+ XP\b(?!\s*\$)/)
      expect(source, file).not.toMatch(/\b(?:8|eight) messages\b/i)
      expect(source, file).not.toMatch(/\b30 minutes\b/)
    }
  })

  it('give a round 8 items that close 30 minutes after they open', () => {
    expect(section('Rounds (')).toMatch(/- 8 items\./)
    expect(section('Rounds (')).toMatch(/its expiry \(30 elapsed minutes\s+later\)/)
  })
})
