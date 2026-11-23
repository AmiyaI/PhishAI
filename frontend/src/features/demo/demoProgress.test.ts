import { describe, expect, it } from 'vitest'
import { legitimateResult, missedResult, phishingResult } from '../../test/fixtures.ts'
import { demoReducer, initialDemoState, score } from './demoProgress.ts'

describe('demoReducer', () => {
  it('records a result under the scenario it was graded for, wherever the learner is now', () => {
    let state = demoReducer(initialDemoState, { type: 'next', channel: 'email', total: 5 })
    state = demoReducer(state, { type: 'answered', channel: 'email', scenarioId: 'first', round: 0, result: phishingResult })
    expect(state.email.index).toBe(1)
    expect(Object.keys(state.email.results)).toEqual(['first'])
  })

  it('counts a scenario once however many times it is graded', () => {
    let state = demoReducer(initialDemoState, { type: 'answered', channel: 'email', scenarioId: 'a', round: 0, result: phishingResult })
    state = demoReducer(state, { type: 'answered', channel: 'email', scenarioId: 'a', round: 0, result: phishingResult })
    expect(score(state.email)).toBe(1)
  })

  it('keeps the first result for a scenario', () => {
    let state = demoReducer(initialDemoState, { type: 'answered', channel: 'email', scenarioId: 'a', round: 0, result: missedResult })
    state = demoReducer(state, { type: 'answered', channel: 'email', scenarioId: 'a', round: 0, result: legitimateResult })
    expect(state.email.results['a']).toBe(missedResult)
  })

  it('drops an answer from before the learner started over', () => {
    let state = demoReducer(initialDemoState, { type: 'restart', channel: 'email' })
    state = demoReducer(state, { type: 'answered', channel: 'email', scenarioId: 'a', round: 0, result: phishingResult })
    expect(state.email.results).toEqual({})
    expect(score(state.email)).toBe(0)
  })
})
