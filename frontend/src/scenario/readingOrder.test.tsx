import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import pool from '../../../backend/src/phishai/data/demo_scenarios.json'
import type { AttemptResult, RedFlag, Scenario } from '../api/types.ts'
import { emailScenario, phishingResult, webScenario } from '../test/fixtures.ts'
import { flagsOf, resultInReadingOrder } from './readingOrder.ts'
import { ScenarioView } from './ScenarioView.tsx'

/** The numbers beside the marks, each where it is first met, top to bottom. */
function numbersMet(scenario: Scenario, flags: readonly RedFlag[]): number[] {
  const { container, unmount } = render(<ScenarioView scenario={scenario} evidence={flags.map((flag) => flag.evidence)} />)
  const met = [...container.querySelectorAll<HTMLElement>('mark[data-flag]')].map((mark) => Number(mark.dataset['flag']))
  unmount()
  return [...new Set(met)]
}

describe('flags in reading order', () => {
  const messages = pool.filter((entry) => entry.redFlags.length > 1).map((entry) => [entry.id, entry] as const)

  it.each(messages)('%s: the numbers run down the message', (_, entry) => {
    const scenario = { ...entry, organization: emailScenario.organization } as unknown as Scenario
    const flags = flagsOf(scenario, entry.redFlags as RedFlag[])
    expect(numbersMet(scenario, flags)).toEqual(flags.map((__, index) => index + 1))
  })

  it('follows every field of the frame, in whatever order the flags come', () => {
    const content = { pageTitle: 'one', url: 'https://two.example', brandName: 'three', notice: 'four', formFields: ['five', 'six'], submitLabel: 'seven' }
    const words = ['seven', 'three', 'five', 'two.example', 'six', 'one', 'four']
    const scenario = { ...webScenario, content }
    const flags = flagsOf(scenario, words.map((evidence): RedFlag => ({ category: 'impersonation', evidence })))
    expect(numbersMet(scenario, flags)).toEqual([1, 2, 3, 4, 5, 6, 7])
  })

  it('keeps a flag that is marked nowhere, at the end', () => {
    const flags: RedFlag[] = [{ category: 'impersonation', evidence: 'not in the message' }, ...phishingResult.redFlags]
    expect(flagsOf(emailScenario, flags).at(-1)?.evidence).toBe('not in the message')
    expect(flagsOf(emailScenario, flags)).toHaveLength(flags.length)
  })

  it('gives the same object for the same result', () => {
    const result: AttemptResult = phishingResult
    expect(resultInReadingOrder(emailScenario, result)).toBe(resultInReadingOrder(emailScenario, result))
  })
})
