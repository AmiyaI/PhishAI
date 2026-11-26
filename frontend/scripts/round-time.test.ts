// How it works tells a visitor how long a signed in round stays open. That is typed copy
// (src/features/landing/content.ts, steps), and this test derives the minutes from the backend's
// own rule, RoundRules.time_limit in backend/src/phishai/domain/progression/rounds.py, so the page
// cannot drift from it. The page never parses the backend at run time.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { steps } from '../src/features/landing/content.ts'

const ROUNDS = readFileSync(new URL('../../backend/src/phishai/domain/progression/rounds.py', import.meta.url), 'utf8')

/** A round's time limit in whole minutes, read from the RoundRules field. */
export function roundMinutes(source: string): number {
  const match = /^ {4}time_limit: timedelta = timedelta\((\w+)=(\d+)\)$/m.exec(source)
  if (!match) throw new Error('rounds.py has no RoundRules.time_limit of the form timedelta(<unit>=<n>)')
  const [, unit, value] = match
  const minutes = { minutes: 1, hours: 60 }[unit ?? '']
  if (minutes === undefined) throw new Error(`a time limit in ${String(unit)} is not whole minutes`)
  return Number(value) * minutes
}

/** The How it works step about the decision, the one that names the time limit. */
const decide = () => steps.items.find((step) => step.title === 'Make the call')?.body ?? ''

describe('the round time limit on the landing page', () => {
  it('is the backend rule, in minutes', () => {
    const minutes = roundMinutes(ROUNDS)
    expect(minutes).toBeGreaterThan(0)
    expect(decide()).toContain(`A round stays open for ${String(minutes)} minutes.`)
    // Only one time is named, so no other figure can contradict it.
    expect(decide().match(/\d+/g)).toEqual([String(minutes)])
  })

  it('says no single message is timed and speed earns nothing, which the rules hold to', () => {
    expect(decide()).toContain('No message is timed and speed earns nothing.')
    // XP is paid per answer, round and day, never by answer time (docs/progression.md, XP).
    expect(read('docs/progression.md')).toMatch(/Answer speed is not judged/)
  })

  it('reads minutes and hours, and fails loudly on anything else', () => {
    const line = (value: string) => ROUNDS.replace(/^ {4}time_limit: .*$/m, `    time_limit: timedelta = timedelta(${value})`)
    expect(roundMinutes(line('minutes=45'))).toBe(45)
    expect(roundMinutes(line('hours=1'))).toBe(60)
    expect(() => roundMinutes(line('seconds=90'))).toThrow(/whole minutes/)
    expect(() => roundMinutes(ROUNDS.replace(/^ {4}time_limit: .*$/m, ''))).toThrow(/time_limit/)
  })
})

function read(path: string): string {
  return readFileSync(new URL(`../../${path}`, import.meta.url), 'utf8')
}
