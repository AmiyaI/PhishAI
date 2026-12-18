import { describe, expect, it } from 'vitest'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import { adp, chase, emailScenario, voiceScenario, webScenario } from './fixtures.ts'

describe('test fixtures', () => {
  it('describe their companies exactly as the API does', () => {
    const real = new Map(organizationsFixture.organizations.map((organization) => [organization.id, organization]))
    for (const organization of [chase, adp]) expect(organization).toEqual(real.get(organization.id))
    // Each has a logo, as nearly every company the API returns does, so tests draw one.
    for (const scenario of [emailScenario, voiceScenario, webScenario]) expect(scenario.organization.logo).not.toBeNull()
  })
})
