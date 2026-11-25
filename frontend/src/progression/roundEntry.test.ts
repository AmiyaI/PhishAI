import { describe, expect, it } from 'vitest'
import type { VisitRead } from '../api/useVisitRead.ts'
import { isSettled, roundEntry, settleRound, type RoundFacts } from './roundEntry.ts'

const EXPIRES = '2026-11-24T10:30:00Z'
const BEFORE = Date.parse(EXPIRES) - 60_000
const facts = (round: RoundFacts) => round
const round = (over: Partial<RoundFacts> = {}): RoundFacts => ({ status: 'open', answered: 3, itemCount: 8, expiresAt: EXPIRES, ...over })
const entry = (read: VisitRead<RoundFacts | null>, now = BEFORE) => roundEntry(read, facts, now)

describe('the round entry', () => {
  it('is not settled before this visit read it, nor when that read failed', () => {
    const error = new Error('503')
    expect(entry({ kind: 'unknown' })).toEqual({ kind: 'unknown' })
    expect(entry({ kind: 'loading' })).toEqual({ kind: 'loading' })
    expect(entry({ kind: 'failed', error })).toEqual({ kind: 'failed', error })
    for (const read of [{ kind: 'unknown' }, { kind: 'loading' }, { kind: 'failed', error }] as const) expect(isSettled(entry(read))).toBe(false)
  })

  it('settles on what the read found: none, open, finished or expired', () => {
    expect(entry({ kind: 'read', data: null })).toEqual({ kind: 'none' })
    expect(entry({ kind: 'read', data: round({ status: 'closed' }) })).toEqual({ kind: 'none' })
    expect(entry({ kind: 'read', data: round() })).toMatchObject({ kind: 'open' })
    expect(entry({ kind: 'read', data: round({ answered: 8 }) })).toMatchObject({ kind: 'finished' })
    expect(entry({ kind: 'read', data: round({ status: 'expired' }) })).toMatchObject({ kind: 'expired' })
    for (const data of [null, round(), round({ answered: 8 }), round({ status: 'expired' })]) expect(isSettled(entry({ kind: 'read', data }))).toBe(true)
  })

  it('takes the clock for an expiry the server has not marked yet, and a finished round over its expiry', () => {
    expect(entry({ kind: 'read', data: round() }, Date.parse(EXPIRES))).toMatchObject({ kind: 'expired' })
    expect(entry({ kind: 'read', data: round({ answered: 8, status: 'expired' }) }, Date.parse(EXPIRES))).toMatchObject({ kind: 'finished' })
  })

  it('goes from a failed read back through loading to the answer when retried', () => {
    const steps: VisitRead<RoundFacts | null>[] = [{ kind: 'loading' }, { kind: 'failed', error: new Error('503') }, { kind: 'loading' }, { kind: 'read', data: round() }]
    expect(steps.map((read) => entry(read).kind)).toEqual(['loading', 'failed', 'loading', 'open'])
  })

  it('settles the same way from the outline progression gives Home', () => {
    expect(settleRound(undefined, facts, BEFORE)).toEqual({ kind: 'none' })
  })
})
