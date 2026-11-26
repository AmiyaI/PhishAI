import { afterEach, describe, expect, it, vi } from 'vitest'
import { celebratesHere, claimCompletion, keepRememberedRoundOf, markCelebrated, recallCompletedRound, releaseCompletion } from './lastRound.ts'

const ANA = 'sub-ana'
const BOB = 'sub-bob'

/** Another tab: its own session storage (and so its own tab id); local storage is the device's, shared. */
function anotherTab() {
  window.sessionStorage.clear()
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('who celebrates a completed round', () => {
  it('remembers the round before its completion is sent, so a reload can read the summary back', () => {
    claimCompletion(ANA, 'round-1')
    expect(recallCompletedRound(ANA)).toBe('round-1')
  })

  it('is the tab that asked first, once: not a second tab, and not after its moment played', () => {
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(true)
    // A repeat in the same tab (a retry) keeps the claim.
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(true)
    markCelebrated(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(false)
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(false)
  })

  it('never lets a second tab completing the same round celebrate, even before the first one played', () => {
    claimCompletion(ANA, 'round-1')
    anotherTab()
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(false)
    // The next round is claimed afresh.
    claimCompletion(ANA, 'round-2')
    expect(celebratesHere(ANA, 'round-2')).toBe(true)
  })

  it('gives the claim up when the completion fails, so another tab’s retry may celebrate', () => {
    claimCompletion(ANA, 'round-1')
    releaseCompletion(ANA, 'round-1')
    anotherTab()
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(true)
  })

  it('keeps this page’s claim when storage refuses the write (full)', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    claimCompletion(ANA, 'round-4')
    expect(celebratesHere(ANA, 'round-4')).toBe(true)
  })

  it('works without storage, for this page', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    claimCompletion(ANA, 'round-9')
    expect(celebratesHere(ANA, 'round-9')).toBe(true)
    markCelebrated(ANA, 'round-9')
    expect(celebratesHere(ANA, 'round-9')).toBe(false)
  })

  it('keeps only the signed in account’s claims, and none once signed out', () => {
    claimCompletion(ANA, 'round-1')
    claimCompletion(BOB, 'round-2')
    keepRememberedRoundOf(BOB)
    expect(Object.keys(window.localStorage).filter((key) => key.includes(ANA))).toEqual([])
    expect(celebratesHere(BOB, 'round-2')).toBe(true)
    keepRememberedRoundOf(null)
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-round-celebration:'))).toEqual([])
  })

  it('ignores a claim it cannot read', () => {
    window.localStorage.setItem(`phishai-round-celebration:${ANA}`, '{not json')
    expect(celebratesHere(ANA, 'round-1')).toBe(false)
    claimCompletion(ANA, 'round-1')
    expect(celebratesHere(ANA, 'round-1')).toBe(true)
  })
})
