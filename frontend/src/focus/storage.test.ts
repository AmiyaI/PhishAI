import { afterEach, describe, expect, it, vi } from 'vitest'
import { keepSoundSettingsOf, onLearnerStorageCleanup } from '../reward/sound/soundStore.ts'
import { focusKeys, readLengths, readMix, readSnapshot, writeKind, writeLength, writeSnapshot, writeVolume } from './storage.ts'
import { DEFAULT_LENGTHS, initialTimer, start } from './timer.ts'

const keys = focusKeys('sub-learner')
const other = focusKeys('sub-other')
const timer = start(initialTimer(DEFAULT_LENGTHS))

afterEach(() => {
  vi.restoreAllMocks()
})

describe('the tab’s timer', () => {
  it('is written and read back from this tab’s own storage', () => {
    expect(readSnapshot(keys)).toBeNull()
    expect(writeSnapshot(keys, { timer, savedAt: 123 })).toBe(true)
    expect(readSnapshot(keys)).toEqual({ timer, savedAt: 123 })
    // Never in the storage other tabs share.
    expect(window.localStorage.getItem(keys.timer)).toBeNull()
  })

  it('reads garbage as no timer', () => {
    for (const text of ['{{', 'null', '4', '{"timer":4,"savedAt":1}', JSON.stringify({ timer, savedAt: 'now' }), JSON.stringify({ timer: { ...timer, seq: 0 }, savedAt: 1 })]) {
      window.sessionStorage.setItem(keys.timer, text)
      expect(readSnapshot(keys), text).toBeNull()
    }
  })

  it('works with no storage at all: nothing is read, and a write says it failed', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    expect(readSnapshot(keys)).toBeNull()
    expect(writeSnapshot(keys, { timer, savedAt: 1 })).toBe(false)
    expect(readSnapshot(keys, null)).toBeNull()
    expect(writeSnapshot(keys, { timer, savedAt: 1 }, null)).toBe(false)
    expect(readLengths(keys)).toEqual(DEFAULT_LENGTHS)
    expect(writeLength(keys, 'focus', 40)).toBe(false)
    expect(readMix(keys)).toEqual({ kind: 'brown', volume: 60 })
    expect(writeKind(keys, 'rain')).toBe(false)
    expect(writeVolume(keys, 30)).toBe(false)
  })
})

describe('the preferences', () => {
  it('each field is its own entry: writing one leaves the others, and the last write wins', () => {
    writeLength(keys, 'focus', 40)
    expect(readLengths(keys)).toEqual({ ...DEFAULT_LENGTHS, focus: 40 })
    writeLength(keys, 'short', 9)
    expect(readLengths(keys)).toEqual({ ...DEFAULT_LENGTHS, focus: 40, short: 9 })
    // Another tab changes a different field, then this one the first again: nothing of the other is lost.
    window.localStorage.setItem(keys.length.long, '30')
    writeLength(keys, 'focus', 45)
    expect(readLengths(keys)).toEqual({ focus: 45, short: 9, long: 30, every: 4 })
  })

  it('keeps every value within its limits, and reads garbage as the default', () => {
    window.localStorage.setItem(keys.length.focus, '9999')
    window.localStorage.setItem(keys.length.short, 'lots')
    window.localStorage.setItem(keys.length.long, '')
    expect(readLengths(keys)).toMatchObject({ focus: 90, short: 5, long: 15 })
    window.localStorage.setItem(keys.kind, 'thunder')
    window.localStorage.setItem(keys.volume, '900')
    expect(readMix(keys)).toEqual({ kind: 'brown', volume: 100 })
    window.localStorage.setItem(keys.volume, 'loud')
    expect(readMix(keys).volume).toBe(60)
  })

  it('the kind and the volume are written alone', () => {
    writeKind(keys, 'rain')
    expect(readMix(keys)).toEqual({ kind: 'rain', volume: 60 })
    writeVolume(keys, 20)
    expect(readMix(keys)).toEqual({ kind: 'rain', volume: 20 })
  })
})

describe('signing out, or another learner signing in', () => {
  it('removes the timer of this tab and the preferences with the one cleanup, and a new reader finds nothing', () => {
    writeSnapshot(keys, { timer, savedAt: 1 })
    writeLength(keys, 'focus', 40)
    writeVolume(keys, 20)
    keepSoundSettingsOf(null)
    expect(readSnapshot(keys)).toBeNull()
    expect(window.sessionStorage.getItem(keys.timer)).toBeNull()
    expect(readLengths(keys)).toEqual(DEFAULT_LENGTHS)
    expect(readMix(keys).volume).toBe(60)
  })

  it('another learner never sees the previous learner’s timer, and the previous one does not keep it either', () => {
    writeSnapshot(keys, { timer, savedAt: 1 })
    keepSoundSettingsOf('sub-other')
    expect(readSnapshot(other)).toBeNull()
    expect(readSnapshot(keys)).toBeNull()
    writeSnapshot(other, { timer, savedAt: 2 })
    keepSoundSettingsOf('sub-other')
    expect(readSnapshot(other)).toEqual({ timer, savedAt: 2 })
  })

  it('tells what holds the same in memory, in the same call, which learner stays', () => {
    const told: (string | null)[] = []
    const off = onLearnerStorageCleanup((kept) => told.push(kept))
    keepSoundSettingsOf('sub-other')
    keepSoundSettingsOf(null)
    off()
    keepSoundSettingsOf(null)
    expect(told).toEqual(['sub-other', null])
  })
})
