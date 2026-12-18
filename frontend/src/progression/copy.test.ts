import { describe, expect, it } from 'vitest'
import type { Calibration } from '../api/types.ts'
import { calibrationLine, calibrationRatesLine, calibrationSample, otherXpLine, formatDay, freezeLine, percent, revisitLine, roundCallsLine, roundStatusNote, score, streakChangeLine, streakStatusLine } from './copy.ts'

const calibration = (over: Partial<Calibration> = {}): Calibration => ({ hits: 3, misses: 1, falseAlarms: 0, correctRejections: 4, ...over })

describe('progression copy', () => {
  it('describes every streak status, with the days at stake', () => {
    const streak = { days: 4, longest: 6, freezeAvailableThisWeek: true }
    expect(streakStatusLine({ ...streak, status: 'due_today' })).toBe('Finish a round today to keep your 4 day streak.')
    expect(streakStatusLine({ ...streak, days: 1, status: 'due_today' })).toBe('Finish a round today to keep your 1 day streak.')
    expect(streakStatusLine({ ...streak, status: 'freeze_pending' })).toMatch(/weekly freeze keeps your 4 day streak\.$/)
    expect(streakStatusLine({ ...streak, days: 0, status: 'paused' })).toBe('Your streak paused. Finish a round to start a new one.')
    expect(streakStatusLine({ ...streak, days: 0, status: 'not_started' })).toBe('Finish a round to start a streak.')
    expect(streakStatusLine({ ...streak, status: 'done_today' })).toBe('Today counts. Come back tomorrow to keep it going.')
  })

  it('says whether the weekly freeze is ready', () => {
    expect(freezeLine({ days: 2, longest: 2, status: 'done_today', freezeAvailableThisWeek: true })).toMatch(/ready/)
    expect(freezeLine({ days: 2, longest: 2, status: 'done_today', freezeAvailableThisWeek: false })).toMatch(/used/)
  })

  it('describes every streak change, naming the day a freeze covered', () => {
    expect(streakChangeLine({ change: 'extended', days: 1, longest: 1 })).toBe('Your streak starts today.')
    expect(streakChangeLine({ change: 'extended', days: 5, longest: 5 })).toBe('Day 5 of your streak.')
    expect(streakChangeLine({ change: 'freeze_used', days: 6, longest: 6, frozenDay: '2026-11-23' })).toBe(
      'Your weekly freeze covered Monday, November 23, so your streak goes on. Day 6.',
    )
    expect(streakChangeLine({ change: 'reset', days: 1, longest: 9 })).toBe('A new streak starts today. Your longest so far is 9 days.')
    expect(streakChangeLine({ change: 'already_counted', days: 3, longest: 3 })).toMatch(/already counts/)
    expect(streakChangeLine({ change: 'not_counted', days: 3, longest: 3 })).toMatch(/did not count/)
  })

  it('says about three weeks for a revisit, from the time elapsed when it is shown, never an exact count', () => {
    const met = { lastSeenOn: '2026-10-01', daysSinceSeen: 22 }
    const at = (iso: string) => Date.parse(iso)
    const three = 'You met this story about three weeks ago, about another company.'
    // The boundary: the end of the date it was met, 21 days on, and the whole day around it.
    expect(revisitLine(met, at('2026-10-22T23:59:59.999Z'))).toBe(three)
    expect(revisitLine(met, at('2026-10-23T00:00:00Z'))).toBe(three)
    // A midnight crossing (first meeting 23:59Z, shown just after local midnight a day later) changes nothing.
    expect(revisitLine(met, at('2026-10-24T00:01:00Z'))).toBe(three)
    // The API's whole-day figure is ignored: the line follows the clock, which moves on while a tab stays open.
    expect(revisitLine({ ...met, daysSinceSeen: 40 }, at('2026-10-23T00:00:00Z'))).toBe(three)
    expect(revisitLine(met, at('2026-11-12T00:00:00Z'))).toBe('You met this story about 6 weeks ago, about another company.')
    expect(revisitLine(met, at('2026-10-23T00:00:00Z'))).not.toMatch(/\d+ days/)
    // No time claim when the date is malformed, ahead of this clock, or the clock is behind it.
    const before = 'You met this story before, about another company.'
    expect(revisitLine({ lastSeenOn: 'invalid', daysSinceSeen: 22 }, at('2026-10-23T00:00:00Z'))).toBe(before)
    expect(revisitLine({ lastSeenOn: '2026-12-01', daysSinceSeen: 22 }, at('2026-10-23T00:00:00Z'))).toBe(before)
    expect(revisitLine(met, at('2026-09-01T00:00:00Z'))).toBe(before)
    // An impossible calendar date is no date: Date.parse would roll 02-30 into March and claim 38 weeks.
    for (const lastSeenOn of ['2026-02-30', '2026-13-01', '2026-00-10', '2026-04-31', '2027-02-29']) {
      expect(revisitLine({ lastSeenOn, daysSinceSeen: 22 }, at('2026-12-01T00:00:00Z'))).toBe(before)
    }
    // A leap day is a date in a leap year only.
    expect(revisitLine({ lastSeenOn: '2028-02-29', daysSinceSeen: 22 }, at('2028-03-22T00:00:00Z'))).toBe(three)
    expect(revisitLine({ lastSeenOn: '2100-02-29', daysSinceSeen: 22 }, at('2100-03-22T00:00:00Z'))).toBe(before)
  })

  it('reads a local date as the calendar date it names, in any zone', () => {
    expect(formatDay('2026-01-01')).toBe('Thursday, January 1')
  })

  it('explains a round that did not count, and says nothing for one that did', () => {
    expect(roundStatusNote('counts')).toBeNull()
    for (const status of ['too_few_fresh', 'too_small', 'abandoned'] as const) expect(roundStatusNote(status)).toMatch(/XP/)
  })

  it('puts the lean in one sentence, and says how to see it before there is one', () => {
    // Both kinds answered but no lean sent: never claims a kind is missing.
    expect(calibrationLine(calibration())).toBe('Your lean is not available for these answers yet.')
    expect(calibrationLine(calibration())).not.toMatch(/once you have answered both/)
    expect(calibrationLine(calibration({ bias: 'cautious' }))).toMatch(/^You lean cautious/)
    expect(calibrationLine(calibration({ bias: 'balanced' }))).toMatch(/^You lean neither way/)
    expect(calibrationLine(calibration({ bias: 'trusting' }))).toMatch(/^You lean trusting/)
  })

  it('says what has been seen, never what to do, while the lean waits on a kind of message a round may not hold', () => {
    const none = { hits: 0, misses: 0, falseAlarms: 0, correctRejections: 0 }
    const onlyPhishing = calibrationLine({ ...none, hits: 2, misses: 1 })
    const onlyReal = calibrationLine({ ...none, correctRejections: 3 })
    expect(onlyPhishing).toBe('Your recent answers are all to phishing messages. Your lean shows once they include some real messages too.')
    expect(onlyReal).toBe('Your recent answers are all to real messages. Your lean shows once they include some phishing messages too.')
    expect(calibrationLine(none)).toBe('Your lean shows once you have answered both phishing and real messages.')
    for (const line of [onlyPhishing, onlyReal, calibrationLine(none)]) expect(line).not.toMatch(/^Answer/)
  })

  it.each([
    [0, /^This round had only real messages/],
    [1, /this one had 1 phishing, so it names none/],
    [2, /this one had 2 phishing, so it names none/],
    [3, /^You lean /],
  ])('reads a mixed round with %i of the scarcer kind from the counts, not from the lean being absent', (count, expected) => {
    // The API names a round's lean only from 3 answers of each kind (backend ROUND_BIAS_MIN_PER_KIND).
    const bias = count >= 3 ? ({ bias: 'balanced' } as const) : {}
    const line = roundCallsLine({ hits: count, misses: 0, falseAlarms: 1, correctRejections: 5, ...bias })
    expect(line).toMatch(expected)
    expect(line).not.toMatch(/once you have answered both/)
    // The same with the scarcer kind real.
    const mirrored = roundCallsLine({ hits: 5, misses: 0, falseAlarms: 0, correctRejections: count, ...bias })
    if (count > 0 && count < 3) expect(mirrored).toMatch(new RegExp(`this one had ${String(count)} real, so it names none`))
  })

  it('reads a round of one kind plainly, and a round with no answers not at all', () => {
    const none = { hits: 0, misses: 0, falseAlarms: 0, correctRejections: 0 }
    expect(roundCallsLine({ ...none, hits: 3, misses: 5 })).toMatch(/^This round had only phishing messages, so it says nothing about how you treat real ones\./)
    expect(roundCallsLine({ ...none, correctRejections: 8 })).toMatch(/^This round had only real messages, so it says nothing about how you treat phishing\./)
    expect(roundCallsLine(none)).toBeNull()
    // A mixed round keeps the lean's own sentence.
    expect(roundCallsLine(calibration({ bias: 'balanced' }))).toBe(calibrationLine(calibration({ bias: 'balanced' })))
  })

  it('says nothing about accuracy in the lean, so poor but symmetric results are not praised', () => {
    // Catches 2 of 4 phishing and clears 2 of 4 real messages: balanced, and not doing well.
    const poor = calibration({ hits: 2, misses: 2, falseAlarms: 2, correctRejections: 2, bias: 'balanced' })
    const line = calibrationLine(poor)
    expect(line).not.toMatch(/catch|without|well|good|great|accurate/i)
    expect(calibrationRatesLine(poor)).toBe('Phishing caught: 2 of 4 (50%). Real messages flagged as phishing: 2 of 4 (50%).')
    for (const bias of ['cautious', 'balanced', 'trusting'] as const) {
      expect(calibrationLine(calibration({ bias }))).not.toMatch(/catch|without|well|good|great|accurate/i)
    }
  })

  it('shows the two rates only when both kinds of message were answered', () => {
    expect(calibrationRatesLine(calibration({ hits: 0, misses: 0 }))).toBeNull()
    expect(calibrationRatesLine(calibration({ correctRejections: 0, falseAlarms: 0 }))).toBeNull()
    expect(calibrationSample(calibration({ hits: 2, misses: 1, falseAlarms: 0, correctRejections: 1 }))).toBe(4)
  })

  it('says what else earns XP only when it is true', () => {
    const base = { reviewItems: 2, reviewXpLeft: 3, analysisXpLeft: 2 }
    expect(otherXpLine(base)).toBe('Reviews and the analyzer still earn XP today.')
    expect(otherXpLine({ ...base, reviewItems: 0 })).toBe('The analyzer still earns XP today.')
    expect(otherXpLine({ ...base, reviewXpLeft: 0 })).toBe('The analyzer still earns XP today.')
    expect(otherXpLine({ ...base, analysisXpLeft: 0 })).toBe('Reviews still earn XP today.')
    expect(otherXpLine({ reviewItems: 0, reviewXpLeft: 3, analysisXpLeft: 0 })).toBeNull()
  })

  it('does not ask for a round that cannot be played', () => {
    const streak = { days: 4, longest: 6, freezeAvailableThisWeek: true }
    expect(streakStatusLine({ ...streak, status: 'due_today' }, 'limit')).toBe('You have a 4 day streak. A streak counts one finished round a day. No round can be started today.')
    expect(streakStatusLine({ ...streak, status: 'freeze_pending' }, 'none')).toMatch(/No new round is available right now\.$/)
    expect(streakStatusLine({ ...streak, days: 0, status: 'paused' }, 'limit')).toMatch(/^Your streak is paused\./)
    for (const status of ['due_today', 'freeze_pending', 'paused'] as const) {
      expect(streakStatusLine({ ...streak, status }, 'limit')).not.toMatch(/Finish a round/)
    }
  })

  it('scores right answers from the calibration counts', () => {
    expect(score(calibration())).toEqual({ right: 7, answered: 8 })
    expect(percent(1, 3)).toBe(33)
    expect(percent(0, 0)).toBeNull()
  })
})
