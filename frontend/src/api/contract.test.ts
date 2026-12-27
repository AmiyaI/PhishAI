import { describe, expect, it } from 'vitest'
import demoPool from '../../../backend/src/phishai/data/demo_scenarios.json'
import generated from '../../../backend/tests/fixtures/generated_scenarios.json'
import organizationsFixture from '../../../backend/tests/fixtures/organizations.json'
import {
  analysis,
  analysisWithXp,
  demoScenarios,
  legitimateResult,
  missedResult,
  phishingResult,
  scenarioAudio,
} from '../test/fixtures.ts'
import {
  PLANNED,
  achievements,
  gradedAnswer,
  levelAt,
  newLearner,
  noFillsPractice,
  openRound,
  outOfPractice,
  preparingPractice,
  readyPractice,
  regularLearner,
  reviewItems,
  reviewResult,
  roundWith,
  summaryOf,
  withLevelUp,
} from '../test/progression.ts'
import { graded, organizationsById, served, type StoredScenario } from '../test/served.ts'
import { responseViolation, violation } from './contract.ts'
import { SCHEMAS as SITE_SCHEMAS } from './responseSchemas.ts'
import { SCHEMAS as TEAM_SCHEMAS } from './teamResponseSchemas.ts'
import { SCENARIO_TYPES } from './types.ts'
import { ACTIVITY, INVITATIONS, INVITATION_TOKEN, MEMBERS, NO_TEAM, REPORT, myTeam } from '../test/team.ts'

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
    for (const value of [analysis, analysisWithXp]) expect(responseViolation('post', '/v1/analyses', 200, value)).toBeNull()
    expect(responseViolation('post', '/v1/practice-pool/items/{itemId}/audio', 200, scenarioAudio)).toBeNull()
  })

  const failNoPlanned = (): never => {
    throw new Error('no planned scenario')
  }
  it('checks a revisit\'s date: a malformed one is a contract error, a well formed one passes', () => {
    const planned = PLANNED[0] ?? failNoPlanned()
    const answer = (lastSeenOn: string) => ({ ...gradedAnswer(planned, 'phishing', 70), revisit: { lastSeenOn, daysSinceSeen: 22 } })
    const check = (lastSeenOn: string) => responseViolation('post', '/v1/rounds/{roundId}/items/{itemId}/answer', 200, answer(lastSeenOn))
    expect(check('2026-10-01')).toBeNull()
    expect(check('invalid')).not.toBeNull()
    expect(check('2026-10-01T00:00:00Z')).not.toBeNull()
  })

  it('accepts every progression fixture the tests serve', () => {
    const ok = (method: string, path: string, status: number, body: unknown) => {
      expect(responseViolation(method, path, status, body), path).toBeNull()
    }
    for (const answered of [0, 3, 8]) {
      ok('get', '/v1/rounds/current', 200, roundWith({ answered }))
      ok('post', '/v1/rounds', 201, { round: roundWith({ answered }) })
    }
    ok('get', '/v1/rounds/current', 200, roundWith({ answered: 2, status: 'expired' }))
    ok('post', '/v1/rounds', 201, { round: roundWith(), closedRound: summaryOf({ status: 'abandoned', right: 3 }) })
    for (const planned of PLANNED) {
      for (const verdict of ['phishing', 'legitimate'] as const) {
        ok('post', '/v1/rounds/{roundId}/items/{itemId}/answer', 200, gradedAnswer(planned, verdict, 70))
      }
    }
    for (const xpBefore of [0, 70, 262, 4900, 6000]) ok('post', '/v1/rounds/{roundId}/completion', 200, summaryOf({ xpBefore }))
    for (const status of ['too_few_fresh', 'too_small', 'abandoned'] as const) ok('post', '/v1/rounds/{roundId}/completion', 200, summaryOf({ status, right: 5 }))
    ok('post', '/v1/rounds/{roundId}/completion', 200, summaryOf({ streak: { change: 'freeze_used', days: 5, longest: 5, frozenDay: '2026-11-23', milestone: 3 }, earned: ['steady'] }))
    for (const practice of [readyPractice, preparingPractice, noFillsPractice, outOfPractice]) {
      ok('get', '/v1/me/progression', 200, { ...regularLearner, practice })
    }
    ok('get', '/v1/me/progression', 200, newLearner)
    ok('get', '/v1/me/progression', 200, { ...regularLearner, openRound })
    ok('get', '/v1/me/progression', 200, { ...regularLearner, openRound: { ...openRound, status: 'expired' }, achievements: achievements(['comeback', 'first_catch']) })
    ok('post', '/v1/rounds/{roundId}/items/{itemId}/answer', 200, withLevelUp)
    ok('post', '/v1/practice-pool/items', 201, { itemsNeeded: 2 })
    ok('get', '/v1/me/reviews', 200, { items: reviewItems })
    for (const verdict of ['phishing', 'legitimate'] as const) ok('post', '/v1/me/reviews/{itemId}/answer', 200, reviewResult('call', verdict))
    for (const xp of [0, 79, 80, 4939, 4940, 9000]) expect(violation({ $ref: 'LevelProgress' }, levelAt(xp)), String(xp)).toBeNull()
    // The practice member of pool_exhausted and out_of_practice (the client checks it as it reads the problem).
    for (const practice of [preparingPractice, noFillsPractice, outOfPractice]) expect(violation({ $ref: 'Practice' }, practice)).toBeNull()
  })

  it('accepts every team fixture the tests serve, and refuses a team nobody runs', () => {
    const ok = (method: string, path: string, status: number, body: unknown) => {
      expect(responseViolation(method, path, status, body), path).toBeNull()
    }
    for (const member of MEMBERS) ok('get', '/v1/team', 200, myTeam(member.id))
    ok('get', '/v1/team', 200, NO_TEAM)
    ok('get', '/v1/team/report', 200, REPORT)
    ok('get', '/v1/team/invitations', 200, INVITATIONS)
    ok('get', '/v1/team/activity', 200, ACTIVITY)
    ok('post', '/v1/team/invitations', 201, { token: INVITATION_TOKEN, invitation: INVITATIONS.invitations[0] })
    // minItems: a report has at least its owner.
    expect(responseViolation('get', '/v1/team/report', 200, { ...REPORT, members: [] })).toBe('$.members has fewer than 1 items')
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
    const weakest = { ...regularLearner, byCategory: [{ category: 'future_sign', seen: 2, caught: 1 }] }
    expect(responseViolation('get', '/v1/me/progression', 200, weakest)).toBeNull()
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

  it('opens only the enums meant to grow: red flag categories, the progression ones from 1.7.0 and what a team’s log names', () => {
    const open = Object.entries({ ...SITE_SCHEMAS, ...TEAM_SCHEMAS }).filter(([, schema]) => schema.open === true).map(([name]) => name)
    expect(open.sort()).toEqual(
      ['AnswerPhase', 'CapReason', 'FixItCause', 'FixItState', 'IndicatorCategory', 'ModuleEventKind', 'ModuleStatus', 'RoundKind', 'TeamActivityKind'],
    )
  })

  it('has a schema for every success response and every schema they refer to', () => {
    expect(responseViolation('get', '/v1/unknown', 200, {})).toBe('the contract defines no get /v1/unknown 200 response')
    expect(Object.keys(SITE_SCHEMAS)).toEqual(expect.arrayContaining(['Scenario', 'EmailScenario', 'VoiceScenario', 'WebScenario', 'Organization', 'AttemptResult', 'Analysis', 'Round', 'RoundSummary', 'Progression', 'Practice']))
  })
})
