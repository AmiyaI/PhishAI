import { describe, expect, it } from 'vitest'
import demoPool from '../../../backend/src/phishai/data/demo_scenarios.json'
import generated from '../../../backend/tests/fixtures/generated_scenarios.json'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import {
  analysis,
  demoScenarios,
  emptyProgress,
  legitimateResult,
  missedResult,
  phishingResult,
  progress,
  scenarioAudio,
} from '../test/fixtures.ts'
import { graded, organizationsById, served, type StoredScenario } from '../test/served.ts'
import { responseViolation, violation } from './contract.ts'
import { SCHEMAS } from './responseSchemas.ts'
import { SCENARIO_TYPES } from './types.ts'

const ORGANIZATIONS = organizationsById(organizationsFixture)
const stored = [...(demoPool as StoredScenario[]), ...(generated as StoredScenario[])]
const scenario = (value: unknown) => violation({ $ref: 'Scenario' }, value)

describe('the response contract', () => {
  it('accepts every scenario the backend ships and generates, as served', () => {
    for (const item of stored) {
      expect(scenario(served(item, ORGANIZATIONS)), item.id).toBeNull()
      expect(violation({ $ref: 'AttemptResult' }, graded(item, 'phishing')), item.id).toBeNull()
    }
    expect(responseViolation('get', '/v1/demo/scenarios', 200, { scenarios: (demoPool as StoredScenario[]).map((item) => served(item, ORGANIZATIONS)) })).toBeNull()
  })

  it('accepts every fixture the tests serve, so tests render what the API can send', () => {
    for (const type of SCENARIO_TYPES) expect(responseViolation('get', '/v1/demo/scenarios', 200, { scenarios: demoScenarios(type) })).toBeNull()
    for (const result of [phishingResult, missedResult, legitimateResult]) expect(responseViolation('post', '/v1/scenarios/{scenarioId}/attempts', 200, result)).toBeNull()
    for (const value of [progress, emptyProgress]) expect(responseViolation('get', '/v1/me/progress', 200, value)).toBeNull()
    expect(responseViolation('post', '/v1/analyses', 200, analysis)).toBeNull()
    expect(responseViolation('post', '/v1/scenarios/{scenarioId}/audio', 200, scenarioAudio)).toBeNull()
  })

  it('names what is wrong, by path', () => {
    const [first] = demoScenarios('web')
    expect(scenario({ ...first, organization: { ...first?.organization, color: '#ff9900' } })).toBe('$.organization.color does not match ^#[0-9A-F]{6}$')
    expect(scenario({ ...first, organization: { ...first?.organization, logo: '../x' } })).toBe('$.organization.logo does not match ^[a-z0-9]+$')
    expect(scenario({ ...first, organization: { ...first?.organization, logo: null } })).toBeNull()
    expect(scenario({ ...first, difficulty: 6 })).toBe('$.difficulty is above 5')
    expect(scenario({ ...first, content: { ...first?.content, formFields: ['Email', 3] } })).toBe('$.content.formFields[1] is integer, not string')
    expect(scenario({ ...first, type: 'email' })).toBe('$.content.fromName is missing')
    expect(scenario('a string')).toBe('$.type is not one of email, voice, web')
    expect(scenario(null)).toBe('$.type is not one of email, voice, web')
  })

  it('has a schema for every success response and every schema they refer to', () => {
    expect(responseViolation('get', '/v1/unknown', 200, {})).toBe('the contract defines no get /v1/unknown 200 response')
    expect(Object.keys(SCHEMAS)).toEqual(expect.arrayContaining(['Scenario', 'EmailScenario', 'VoiceScenario', 'WebScenario', 'Organization', 'AttemptResult', 'Progress', 'Analysis']))
  })
})
