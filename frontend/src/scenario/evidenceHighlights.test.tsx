// Every red flag the API can return highlights in the scenario as rendered. The backend
// returns each flag's evidence as the exact text of one content field (see
// backend/src/phishai/domain/models.py, evidence_excerpt), so this holds for the demo pool
// as it ships and for generated scenarios as validation builds them from model output.
import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import demoPool from '../../../backend/src/phishai/data/demo_scenarios.json'
import generated from '../../../backend/tests/fixtures/generated_scenarios.json'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import type { Scenario } from '../api/types.ts'
import { organizationsById, served, type StoredScenario } from '../test/served.ts'
import { ScenarioView } from './ScenarioView.tsx'

const ORGANIZATIONS = organizationsById(organizationsFixture)

// Rendered as the API serves them, with the company resolved, so the branded layouts
// (logo band, button, browser tab, caller picture) are what the flags are found in.
function cases(source: readonly StoredScenario[]): [string, Scenario, string[]][] {
  return source
    .filter((scenario) => scenario.redFlags.length > 0)
    .map((scenario) => [scenario.id, served(scenario, ORGANIZATIONS), scenario.redFlags.map((flag) => flag.evidence)])
}

const demo = cases(demoPool as StoredScenario[])
const samples = cases(generated as StoredScenario[])

function highlightedFlags(scenario: Scenario, evidence: string[]): number[] {
  const { container, unmount } = render(<ScenarioView scenario={scenario} evidence={evidence} />)
  const flags = [...container.querySelectorAll('mark[data-flag]')].map((mark) => Number(mark.getAttribute('data-flag')))
  unmount()
  return [...new Set(flags)].sort((a, b) => a - b)
}

describe('red flag highlighting', () => {
  it('has scenarios with red flags to check', () => {
    expect(demo.length).toBeGreaterThanOrEqual(6)
    expect(samples.length).toBeGreaterThanOrEqual(3)
  })

  it.each(demo)('highlights every red flag of demo scenario %s', (_id, scenario, evidence) => {
    expect(highlightedFlags(scenario, evidence)).toEqual(evidence.map((_, index) => index + 1))
  })

  it.each(samples)('highlights every red flag of generated sample %s', (_id, scenario, evidence) => {
    expect(highlightedFlags(scenario, evidence)).toEqual(evidence.map((_, index) => index + 1))
  })
})
