// Holds the site's copy of the progression rules to docs/progression.md, which states
// what the API implements (backend/src/phishai/domain/progression/). The site draws the
// level ladder from src/progression/levels.ts; if the rules change, this fails until the
// ladder does too.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { MAX_LEVEL, levelStart, levelStep, titleFor } from '../src/progression/levels.ts'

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

  it('state the daily limits the screens describe', () => {
    // ReviewPage and AnalyzePage say these in words (src/progression/copy.ts).
    const xp = section('XP (')
    expect(xp).toMatch(/Reviewing a past miss \| 5, for the first 3 a day/)
    expect(xp).toMatch(/Analyzing a real message \| 10, for the first 2 a day/)
    expect(xp).toMatch(/Finishing a real round \| 10 \|/)
    expect(xp).toMatch(/First real round of the day \| 10 more/)
  })

  it('give a round 8 items that close 30 minutes after they open', () => {
    expect(section('Rounds (')).toMatch(/- 8 items\./)
    expect(section('Rounds (')).toMatch(/its expiry \(30 elapsed minutes\s+later\)/)
  })
})
