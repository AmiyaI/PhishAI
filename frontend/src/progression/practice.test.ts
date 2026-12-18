import { describe, expect, it } from 'vitest'
import type { OpenRound, Practice } from '../api/types.ts'
import { nextStep } from './practice.ts'

const ready: Practice = { status: 'ready', itemsNeeded: 0, fillsAvailable: 4, freshRoundsLeft: 12 }
/** Ten minutes into the open round below. */
const NOW = Date.parse('2026-11-24T10:10:00Z')
const open: OpenRound = { id: 'round-0001', status: 'open', openedAt: '2026-11-24T10:00:00Z', expiresAt: '2026-11-24T10:30:00Z', itemCount: 8, answered: 3 }

describe('the next step on the home screen', () => {
  it('resumes an open round before anything else, whatever practice says', () => {
    expect(nextStep({ openRound: open, practice: { ...ready, status: 'out_of_practice', freshRoundsLeft: 0 } }, NOW)).toEqual({ kind: 'resume', round: open })
  })

  it('offers a new round in place of an expired one', () => {
    const expired = { ...open, status: 'expired' as const }
    expect(nextStep({ openRound: expired, practice: ready }, NOW)).toEqual({ kind: 'expired', round: expired })
  })

  it('reads an open round past its expiry by the clock as expired, as the round page does', () => {
    expect(nextStep({ openRound: open, practice: ready }, Date.parse(open.expiresAt))).toEqual({ kind: 'expired', round: open })
  })

  it('sees a round with every item answered as finished, open or expired, never as timed out', () => {
    const done = { ...open, answered: 8 }
    expect(nextStep({ openRound: done, practice: ready }, NOW)).toEqual({ kind: 'finished', round: done })
    expect(nextStep({ openRound: { ...done, status: 'expired' }, practice: ready }, NOW)).toEqual({ kind: 'finished', round: { ...done, status: 'expired' } })
  })

  it('starts when ready, prepares when it can, and waits when today allows no fills', () => {
    expect(nextStep({ practice: ready }, NOW)).toEqual({ kind: 'start' })
    expect(nextStep({ practice: { ...ready, status: 'preparing', itemsNeeded: 3, fillsAvailable: 5 } }, NOW)).toEqual({ kind: 'prepare', itemsNeeded: 3, fillsAvailable: 5 })
    expect(nextStep({ practice: { ...ready, status: 'preparing', itemsNeeded: 3, fillsAvailable: 0 } }, NOW)).toEqual({ kind: 'wait', itemsNeeded: 3 })
  })

  it('says out of practice as its own state', () => {
    expect(nextStep({ practice: { status: 'out_of_practice', itemsNeeded: 0, fillsAvailable: 0, freshRoundsLeft: 0 } }, NOW)).toEqual({ kind: 'out-of-practice', nextRevisitAt: null })
    // Contract 1.9.0: when stories met before come back.
    const at = '2026-12-24T00:00:00Z'
    expect(nextStep({ practice: { status: 'out_of_practice', itemsNeeded: 0, fillsAvailable: 0, freshRoundsLeft: 0, nextRevisitAt: at } }, NOW)).toEqual({ kind: 'out-of-practice', nextRevisitAt: at })
  })
})
