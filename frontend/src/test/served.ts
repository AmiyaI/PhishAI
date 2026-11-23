// The backend's shipped scenarios as the API serves them, for tests that use the real
// demo pool (backend/src/phishai/data/demo_scenarios.json) or the generated samples
// (backend/tests/fixtures/generated_scenarios.json). Both files hold stored scenarios:
// with their answer, and with the company as a reference (`organization: {id}`). The API
// returns a view instead (backend models.Scenario.view): the answer withheld and the
// company resolved from organizations.py, which backend/tests/fixtures/organizations.json
// mirrors. This does the same, so tests render exactly what the site receives.
import type { AttemptResult, Organization, RedFlag, Scenario, ScenarioType, Verdict } from '../api/types.ts'

export type StoredScenario = {
  id: string
  type: ScenarioType
  difficulty: number
  content: Record<string, unknown>
  answer: Verdict
  redFlags: RedFlag[]
  explanation: string
  organization: { id: string }
}

export type OrganizationsFixture = { simpleIcons: string; organizations: Organization[] }

export function organizationsById(fixture: OrganizationsFixture): Map<string, Organization> {
  return new Map(fixture.organizations.map((organization) => [organization.id, organization]))
}

/** The scenario as listDemoScenarios or generateScenario returns it. */
export function served(stored: StoredScenario, organizations: Map<string, Organization>): Scenario {
  const organization = organizations.get(stored.organization.id)
  if (!organization) throw new Error(`${stored.id} names ${stored.organization.id}, which is not in organizations.json`)
  return { id: stored.id, type: stored.type, difficulty: stored.difficulty, organization, content: stored.content } as unknown as Scenario
}

/** What grading the scenario with this verdict returns (backend grading.grade). */
export function graded(stored: StoredScenario, verdict: Verdict): AttemptResult {
  return {
    verdict,
    correct: verdict === stored.answer,
    answer: stored.answer,
    redFlags: stored.redFlags,
    explanation: stored.explanation,
  }
}
