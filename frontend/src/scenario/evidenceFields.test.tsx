// A red flag may quote any field of what the learner is shown: the backend accepts evidence
// from every string field of the content but the audio link (evidence_excerpt in
// backend/src/phishai/domain/models.py). So every text field the contract gives a channel's
// content must be on screen in that channel's frame, and a red flag quoting it must be
// marked there. A field the frame leaves out would let a scenario be graded on words the
// learner never saw. (scripts/evidence-fields.test.ts checks that the fields the model is
// told to quote, EVIDENCE_FIELDS, are all contract fields.)
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SCHEMAS } from '../api/responseSchemas.ts'
import type { Scenario } from '../api/types.ts'
import { emailScenario, voiceScenario, webScenario } from '../test/fixtures.ts'
import { ScenarioView } from './ScenarioView.tsx'

/** Content fields that are not text the learner reads (the backend excludes them too). */
const NOT_TEXT = new Set(['audioUrl'])

const CASES: { schema: string; scenario: Scenario }[] = [
  { schema: 'EmailContent', scenario: emailScenario },
  { schema: 'VoiceContent', scenario: voiceScenario },
  { schema: 'WebContent', scenario: webScenario },
]

/** Every text field the contract defines for the content, optional ones included, and whether it is a list. */
function textFields(schema: string): { name: string; list: boolean }[] {
  const properties = SCHEMAS[schema]?.properties
  if (!properties) throw new Error(`The contract has no ${schema}`)
  return Object.entries(properties).flatMap(([name, property]): { name: string; list: boolean }[] => {
    if (NOT_TEXT.has(name)) return []
    if (property.type === 'string') return [{ name, list: false }]
    if (property.type === 'array' && property.items?.type === 'string') return [{ name, list: true }]
    return []
  })
}

/** The scenario with one field replaced by a value found nowhere else (a list field as a list holding it). */
function withField(scenario: Scenario, name: string, list: boolean, value: string): Scenario {
  const content: Record<string, unknown> = { ...scenario.content, [name]: list ? ['Email', value] : value }
  return { ...scenario, content } as Scenario
}

describe('every field a red flag may quote is shown and marked', () => {
  it('finds text fields for each channel in the contract', () => {
    for (const { schema } of CASES) expect(textFields(schema).length).toBeGreaterThanOrEqual(3)
    expect(textFields('WebContent').map((field) => field.name)).toContain('brandName')
  })

  for (const { schema, scenario } of CASES) {
    for (const { name, list } of textFields(schema)) {
      it(`${schema}.${name} is visible in the frame and marks as a red flag`, () => {
        const value = `Quoted ${name} zq81`
        const { container } = render(<ScenarioView scenario={withField(scenario, name, list, value)} evidence={[value]} />)
        const marks = [...container.querySelectorAll('mark[data-flag="1"]')]
        expect(marks.map((mark) => mark.textContent)).toContain(value)
        // At least one mark the learner can see: not inside text for assistive technology only.
        expect(marks.some((mark) => mark.textContent === value && mark.closest('.sr-only, [aria-hidden="true"]') === null)).toBe(true)
      })
    }
  }
})
