import { afterEach, describe, expect, it, vi } from 'vitest'
import { CLAIM_SETTLE_MS, TAB_ID, claimPhaseEnd, focusKeys, isAmbientOwner, readLengths, readMix, takeAmbientOwner } from './storage.ts'

const keys = focusKeys('sub-learner')

/** Web Locks as a browser has them: one holder at a time, the others wait their turn. */
function installLocks() {
  let tail: Promise<unknown> = Promise.resolve()
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: {
      request: (_name: string, callback: () => unknown) => {
        const run = tail.then(() => callback())
        tail = run.catch(() => undefined)
        return run
      },
    },
  })
}
function removeLocks() {
  Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined })
}

afterEach(() => {
  removeLocks()
  vi.useRealTimers()
})

describe('claiming the end of a phase', () => {
  it('under a Web Lock: of two tabs asking in the same instant, exactly one is told yes', async () => {
    installLocks()
    const results = await Promise.all([claimPhaseEnd(keys, 2, 'tab-a'), claimPhaseEnd(keys, 2, 'tab-b')])
    expect(results.filter(Boolean)).toHaveLength(1)
    // Then taken: nobody else rings that phase, and the next phase is free.
    expect(await claimPhaseEnd(keys, 2, 'tab-c')).toBe(false)
    expect(await claimPhaseEnd(keys, 3, 'tab-c')).toBe(true)
  })

  it('without Web Locks: each tab writes a token and only the one left standing rings', async () => {
    vi.useFakeTimers()
    removeLocks()
    const a = claimPhaseEnd(keys, 2, 'tab-a')
    const b = claimPhaseEnd(keys, 2, 'tab-b')
    await vi.advanceTimersByTimeAsync(CLAIM_SETTLE_MS + 5)
    const results = await Promise.all([a, b])
    expect(results.filter(Boolean)).toHaveLength(1)
  })

  it('fails closed: storage that refuses the write, or cannot be read, is no chime', async () => {
    installLocks()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    expect(await claimPhaseEnd(keys, 2)).toBe(false)
    vi.restoreAllMocks()
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    expect(await claimPhaseEnd(keys, 2)).toBe(false)
  })

  it('fails closed without Web Locks too', async () => {
    removeLocks()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    expect(await claimPhaseEnd(keys, 2)).toBe(false)
  })
})

describe('which tab may sound', () => {
  it('is the tab last pressed in; another taking it leaves this one without it', () => {
    expect(isAmbientOwner(keys)).toBe(false)
    expect(takeAmbientOwner(keys)).toBe(true)
    expect(isAmbientOwner(keys)).toBe(true)
    expect(takeAmbientOwner(keys, 'another-tab')).toBe(true)
    expect(isAmbientOwner(keys)).toBe(false)
    expect(isAmbientOwner(keys, 'another-tab')).toBe(true)
    expect(takeAmbientOwner(keys)).toBe(true)
    expect(window.localStorage.getItem(keys.owner)).toBe(TAB_ID)
  })

  it('is nobody when storage cannot be used', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    expect(takeAmbientOwner(keys)).toBe(false)
    expect(isAmbientOwner(keys)).toBe(false)
  })
})

describe('what is stored', () => {
  it('says unreadable storage as null for the lengths, and takes the defaults for none', () => {
    expect(readLengths(keys)).toMatchObject({ focus: 25 })
    window.localStorage.setItem(keys.lengths, '{{')
    expect(readLengths(keys)).toBeNull()
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    expect(readLengths(keys)).toBeNull()
  })

  it('keeps the sound choice to what exists', () => {
    window.localStorage.setItem(keys.mix, JSON.stringify({ kind: 'thunder', volume: 900 }))
    expect(readMix(keys)).toEqual({ kind: 'brown', volume: 100 })
  })
})
