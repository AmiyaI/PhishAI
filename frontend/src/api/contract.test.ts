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

  it('accepts a red flag category it does not know, because that enum is open', () => {
    const graded = { ...phishingResult, redFlags: [{ category: 'quishing_code', evidence: 'Scan the code' }] }
    expect(responseViolation('post', '/v1/scenarios/{scenarioId}/attempts', 200, graded)).toBeNull()
    const weakest = { ...progress, weakestIndicators: [{ category: 'future_sign', missed: 1, seen: 2 }] }
    expect(responseViolation('get', '/v1/me/progress', 200, weakest)).toBeNull()
    const found = { ...analysis, indicators: [{ category: 'future_sign', evidence: 'x', severity: 'low' }] }
    expect(responseViolation('post', '/v1/analyses', 200, found)).toBeNull()
  })

  it('still rejects a category of the wrong type or shape, and unknown values of closed enums', () => {
    const flag = (category: unknown) => ({ ...phishingResult, redFlags: [{ category, evidence: 'Scan the code' }] })
    const graded = (body: unknown) => responseViolation('post', '/v1/scenarios/{scenarioId}/attempts', 200, body)
    expect(graded(flag(3))).toBe('$.redFlags[0].category is integer, not string')
    expect(graded(flag(null))).toBe('$.redFlags[0].category is null, not string')
    expect(graded(flag('Click <here>'))).toBe('$.redFlags[0].category does not match ^[a-z][a-z0-9_]{0,63}$')
    expect(graded(flag(''))).toBe('$.redFlags[0].category does not match ^[a-z][a-z0-9_]{0,63}$')
    expect(graded(flag('a'.repeat(65)))).toBe('$.redFlags[0].category does not match ^[a-z][a-z0-9_]{0,63}$')
    expect(graded({ ...phishingResult, verdict: 'suspicious' })).toBe('$.verdict is not one of phishing, legitimate')
    expect(responseViolation('post', '/v1/analyses', 200, { ...analysis, verdict: 'maybe' })).toMatch(/^\$\.verdict is not one of /)
  })

  it('opens only the enums meant to grow: red flag categories and, from 1.7.0, the progression ones', () => {
    const open = Object.entries(SCHEMAS).filter(([, schema]) => schema.open === true).map(([name]) => name)
    expect(open.sort()).toEqual(
      ['AnswerPhase', 'CapReason', 'FixItCause', 'FixItState', 'IndicatorCategory', 'ModuleEventKind', 'ModuleStatus', 'RoundKind'],
    )
  })

  it('has a schema for every success response and every schema they refer to', () => {
    expect(responseViolation('get', '/v1/unknown', 200, {})).toBe('the contract defines no get /v1/unknown 200 response')
    expect(Object.keys(SCHEMAS)).toEqual(expect.arrayContaining(['Scenario', 'EmailScenario', 'VoiceScenario', 'WebScenario', 'Organization', 'AttemptResult', 'Progress', 'Analysis']))
  })
})
