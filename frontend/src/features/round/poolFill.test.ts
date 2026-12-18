import { describe, expect, it } from 'vitest'
import { DEFAULT_BUSY_SECONDS, MAX_BUSY, fillProgress, fillReducer, startFilling, type FillEvent, type FillState } from './poolFill.ts'

const run = (state: FillState, ...events: FillEvent[]) => events.reduce(fillReducer, state)

describe('preparing a round', () => {
  it('fills while scenarios are needed and stops the moment a round can start', () => {
    const state = run(startFilling(3, 5), { type: 'filled', itemsNeeded: 2, fillsAvailable: 4 }, { type: 'filled', itemsNeeded: 1, fillsAvailable: 3 })
    expect(state).toMatchObject({ status: 'filling', made: 2, itemsNeeded: 1, fillsLeft: 3 })
    expect(fillProgress(state)).toEqual({ done: 2, total: 3 })
    expect(run(state, { type: 'filled', itemsNeeded: 0, fillsAvailable: 2 })).toMatchObject({ status: 'ready', made: 3 })
  })

  it('never makes more fills than today’s limits allowed when it began', () => {
    const state = run(startFilling(5, 2), { type: 'filled', itemsNeeded: 4, fillsAvailable: 1 }, { type: 'filled', itemsNeeded: 3, fillsAvailable: 0 })
    expect(state).toMatchObject({ status: 'stopped', stop: 'limit', made: 2, fillsLeft: 0 })
    expect(startFilling(3, 0)).toMatchObject({ status: 'stopped', stop: 'limit' })
  })

  it('starts at once when nothing is needed, or when the pool turns out to be ready', () => {
    expect(startFilling(0, 4).status).toBe('ready')
    expect(run(startFilling(3, 4), { type: 'pool-ready' })).toMatchObject({ status: 'ready', itemsNeeded: 0 })
  })

  it('waits out a busy answer for its Retry-After, then carries on', () => {
    const waiting = run(startFilling(3, 4), { type: 'busy', retryAfterSeconds: 2, now: 1_000 })
    expect(waiting).toMatchObject({ status: 'waiting', retryAt: 3_000, busy: 1 })
    expect(run(startFilling(3, 4), { type: 'busy', retryAfterSeconds: null, now: 0 }).retryAt).toBe(DEFAULT_BUSY_SECONDS * 1000)
    const resumed = run(waiting, { type: 'resume' })
    expect(resumed).toMatchObject({ status: 'filling', retryAt: null })
    // A success clears the busy count.
    expect(run(resumed, { type: 'filled', itemsNeeded: 2, fillsAvailable: 3 }).busy).toBe(0)
  })

  it('gives up after three busy answers in a row rather than spinning', () => {
    const busy = { type: 'busy', retryAfterSeconds: 1, now: 0 } as const
    const state = run(startFilling(3, 4), busy, { type: 'resume' }, busy, { type: 'resume' }, busy)
    expect(MAX_BUSY).toBe(3)
    expect(state).toMatchObject({ status: 'stopped', stop: 'busy' })
  })

  it('stops for good on a quota refusal, out of practice, or a failed generation', () => {
    const error = new Error('x')
    expect(run(startFilling(3, 4), { type: 'quota', error })).toMatchObject({ status: 'stopped', stop: 'quota', error })
    expect(run(startFilling(3, 4), { type: 'out-of-practice' })).toMatchObject({ status: 'stopped', stop: 'out-of-practice' })
    expect(run(startFilling(3, 4), { type: 'failed', error })).toMatchObject({ status: 'stopped', stop: 'failed', error })
  })

  it('tries again from the latest counts when the learner asks, keeping what was made', () => {
    const stopped = run(startFilling(3, 4), { type: 'filled', itemsNeeded: 2, fillsAvailable: 3 }, { type: 'failed', error: null })
    expect(run(stopped, { type: 'retry', itemsNeeded: 2, fillsAvailable: 3 })).toMatchObject({ status: 'filling', made: 1, fillsLeft: 3, stop: null })
  })

  it('takes both counts from the read after a fill: what is needed is the read’s, and the fills left are never more than it says', () => {
    // The read says 3 are still needed and 1 fill is left, whatever the budget counted down from.
    const state = run(startFilling(3, 5), { type: 'filled', itemsNeeded: 3, fillsAvailable: 1 })
    expect(state).toMatchObject({ status: 'filling', itemsNeeded: 3, fillsLeft: 1, made: 1 })
    expect(run(state, { type: 'filled', itemsNeeded: 2, fillsAvailable: 0 })).toMatchObject({ status: 'stopped', stop: 'limit', itemsNeeded: 2, fillsLeft: 0, made: 2 })
    expect(fillProgress(state)).toEqual({ done: 1, total: 4 })
    // A read that says nothing is needed ends preparing, whatever any earlier count was.
    expect(run(startFilling(3, 5), { type: 'filled', itemsNeeded: 0, fillsAvailable: 4 })).toMatchObject({ status: 'ready', itemsNeeded: 0 })
  })

  it('stops when the read after a fill failed, counts the write once, and goes on only from a read that succeeds', () => {
    const error = new Error('read')
    const unread = run(startFilling(3, 4), { type: 'unread', error })
    expect(unread).toMatchObject({ status: 'stopped', stop: 'unread', made: 1, fillsLeft: 3, itemsNeeded: 3, error })
    // Another failed read is the same write, counted once.
    expect(run(unread, { type: 'unread', error })).toMatchObject({ made: 1, fillsLeft: 3, stop: 'unread' })
    expect(run(unread, { type: 'checked', itemsNeeded: 2, fillsAvailable: 3 })).toMatchObject({ status: 'filling', stop: null, error: null, itemsNeeded: 2, fillsLeft: 3, made: 1 })
    expect(run(unread, { type: 'checked', itemsNeeded: 0, fillsAvailable: 3 })).toMatchObject({ status: 'ready' })
    expect(run(unread, { type: 'checked', itemsNeeded: 2, fillsAvailable: 0 })).toMatchObject({ status: 'stopped', stop: 'limit' })
  })

  it('ignores a resume that arrives when it is not waiting', () => {
    const state = startFilling(3, 4)
    expect(run(state, { type: 'resume' })).toBe(state)
  })
})
