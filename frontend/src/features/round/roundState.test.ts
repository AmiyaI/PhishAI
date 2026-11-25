import { describe, expect, it } from 'vitest'
import type { Round } from '../../api/types.ts'
import type { VisitRead } from '../../api/useVisitRead.ts'
import { roundEntry } from '../../progression/roundEntry.ts'
import { EXPIRES_AT, FIRST_PLANNED, gradedAnswer, roundWith, summaryOf } from '../../test/progression.ts'
import { answeredCount, answersXp, browserTimeZone, firstUnanswered, isExpired, newRoundId, nextPosition, roundFacts, roundView, withResult, type RoundViewInput } from './roundState.ts'

const BEFORE_EXPIRY = Date.parse(EXPIRES_AT) - 60_000
/** The screen for this visit's read (`read`), or for a read that found `round`. */
function view({ read, round, ...over }: Partial<Omit<RoundViewInput, 'entry'>> & { read?: VisitRead<Round | null>; round?: Round | null }) {
  const now = over.now ?? BEFORE_EXPIRY
  const visit: VisitRead<Round | null> = read ?? (round === undefined ? { kind: 'loading' } : { kind: 'read', data: round })
  return roundView({ entry: roundEntry(visit, roundFacts, now), summary: null, position: null, now, ...over })
}

describe('the round state', () => {
  it('counts answers and the XP the server paid for them', () => {
    const round = roundWith({ answered: 3, verdicts: ['phishing', 'phishing', 'phishing'] })
    expect(answeredCount(round)).toBe(3)
    expect(firstUnanswered(round)).toBe(3)
    // 10 for the first (tier 1), nothing for the second (legitimate, answered phishing), 15 for the third (tier 2).
    expect(answersXp(round)).toBe(25)
    expect(firstUnanswered(roundWith({ answered: 8 }))).toBe(-1)
  })

  it('records one result without touching the other items', () => {
    const round = roundWith()
    const next = withResult(round, FIRST_PLANNED.scenario.id, gradedAnswer(FIRST_PLANNED, 'phishing', 0))
    expect(next.items[0]?.result?.correct).toBe(true)
    expect(next.items.slice(1).every((item) => item.result === undefined)).toBe(true)
    expect(round.items[0]?.result).toBeUndefined()
  })

  it('knows a round is expired by its status or its clock', () => {
    expect(isExpired(roundWith(), BEFORE_EXPIRY)).toBe(false)
    expect(isExpired(roundWith(), Date.parse(EXPIRES_AT))).toBe(true)
    expect(isExpired(roundWith({ status: 'expired' }), BEFORE_EXPIRY)).toBe(true)
  })
})

describe('what the round screen shows', () => {
  it('waits until this visit read the round, and shows a failed read as a failure, never as no round', () => {
    expect(view({ read: { kind: 'unknown' } }).kind).toBe('loading')
    expect(view({ read: { kind: 'loading' } }).kind).toBe('loading')
    expect(view({ read: { kind: 'failed', error: new Error('503') } }).kind).toBe('failed')
  })

  it('shows nothing open when there is no round, or only a closed one', () => {
    expect(view({ round: null }).kind).toBe('none')
    expect(view({ round: roundWith({ status: 'closed' }) }).kind).toBe('none')
  })

  it('resumes at the first unanswered item, as after a reload or on another device', () => {
    expect(view({ round: roundWith({ answered: 3 }) })).toMatchObject({ kind: 'item', index: 3, last: false })
  })

  it('keeps an answered item on screen until the learner moves on', () => {
    expect(view({ round: roundWith({ answered: 4 }), position: 3 })).toMatchObject({ kind: 'item', index: 3 })
    expect(view({ round: roundWith({ answered: 8 }), position: 7 })).toMatchObject({ kind: 'item', index: 7, last: true })
  })

  it('finishes once every item is answered and nothing is left to read', () => {
    expect(view({ round: roundWith({ answered: 8 }) }).kind).toBe('finish')
  })

  it('reports an expired round instead of an item that can no longer be answered', () => {
    expect(view({ round: roundWith({ answered: 2 }), now: Date.parse(EXPIRES_AT) }).kind).toBe('expired')
    expect(view({ round: roundWith({ answered: 2, status: 'expired' }) }).kind).toBe('expired')
    // Feedback already given stays readable after expiry.
    expect(view({ round: roundWith({ answered: 2 }), position: 1, now: Date.parse(EXPIRES_AT) })).toMatchObject({ kind: 'item', index: 1 })
  })

  it('shows the summary over everything else once the round closed', () => {
    const summary = { summary: summaryOf(), itemCount: 8 }
    expect(view({ round: null, summary }).kind).toBe('summary')
  })

  it('moves next to the following unanswered item, then back to any skipped one, then the finish', () => {
    const round = roundWith({ answered: 3 })
    expect(nextPosition(round, 2)).toBe(3)
    expect(nextPosition(roundWith({ answered: 8 }), 7)).toBe('finish')
    // Every item answered but the second (answered elsewhere out of order): next from the last goes back to it.
    const all = roundWith({ answered: 8 })
    const gap = { ...all, items: all.items.map((item, index) => (index === 1 ? { scenario: item.scenario } : item)) }
    expect(nextPosition(gap, 7)).toBe(1)
  })
})

describe('starting a round', () => {
  it('sends a time zone in the contract’s shape', () => {
    expect(browserTimeZone()).toMatch(/^[A-Za-z0-9_+-]+(\/[A-Za-z0-9_+-]+)*$/)
  })

  it('chooses a lowercase UUID the contract accepts as a round id', () => {
    const id = newRoundId()
    expect(id).toMatch(/^[a-z0-9-]{8,64}$/)
    expect(newRoundId()).not.toBe(id)
  })
})
