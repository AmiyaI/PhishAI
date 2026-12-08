import { describe, expect, it } from 'vitest'
import {
  DEFAULT_LENGTHS,
  LIMITS,
  MAX_SEQ,
  clampLength,
  elapse,
  formatClock,
  initialTimer,
  parseTimer,
  pause,
  reset,
  skip,
  start,
  statusOf,
  withLengths,
  type Lengths,
  type Timer,
} from './timer.ts'

const MIN = 60_000
const L = DEFAULT_LENGTHS

const running = (lengths = L): Timer => start(initialTimer(lengths))

describe('lengths', () => {
  it('defaults to 25, 5, 15 after 4', () => {
    expect(L).toEqual({ focus: 25, short: 5, long: 15, every: 4 })
  })

  it('keeps every length within its bounds and whole, and takes the default for anything that is not a number', () => {
    expect(clampLength('focus', 1)).toBe(LIMITS.focus.min)
    expect(clampLength('short', 99)).toBe(LIMITS.short.max)
    expect(clampLength('every', 100)).toBe(LIMITS.every.max)
    expect(clampLength('focus', 24.6)).toBe(25)
    for (const bad of ['x', NaN, Infinity, null, undefined]) expect(clampLength('long', bad)).toBe(LIMITS.long.fallback)
  })
})

describe('the clock', () => {
  it('shows what is left rounded up to the second', () => {
    expect(formatClock(25 * MIN)).toBe('25:00')
    expect(formatClock(24 * MIN + 59_001)).toBe('25:00')
    expect(formatClock(1)).toBe('00:01')
    expect(formatClock(0)).toBe('00:00')
    expect(formatClock(-5)).toBe('00:00')
  })
})

describe('time passing', () => {
  it('waits for Start, counts down only while running, and keeps what is left across a pause', () => {
    const ready = initialTimer(L)
    expect(statusOf(ready)).toBe('ready')
    expect(elapse(ready, 10 * MIN, L).timer).toBe(ready)
    const moved = elapse(start(ready), 10 * MIN, L).timer
    expect(moved.left).toBe(15 * MIN)
    const paused = pause(moved)
    expect(statusOf(paused)).toBe('paused')
    expect(elapse(paused, 3 * 60 * MIN, L).timer.left).toBe(15 * MIN)
    expect(elapse(start(paused), 5 * MIN, L).timer.left).toBe(10 * MIN)
  })

  it('never takes less than no time: a negative amount (a clock set back) changes nothing', () => {
    const t = running()
    expect(elapse(t, -10 * MIN, L).timer).toEqual(t)
  })

  it('a focus phase hands over to its break, which runs at once, from the moment focus ended', () => {
    const { timer, ended } = elapse(running(), 25 * MIN + 2000, L)
    expect(ended).toEqual([{ phase: 'focus', ago: 2000 }])
    expect(timer).toMatchObject({ phase: 'short', seq: 2, running: true, auto: true, left: 5 * MIN - 2000 })
  })

  it('a break that ends leaves the next focus phase waiting for Start', () => {
    const { timer, ended } = elapse(running(), 30 * MIN, L)
    expect(ended.map((entry) => entry.phase)).toEqual(['focus', 'short'])
    expect(timer).toMatchObject({ phase: 'focus', block: 2, running: false })
    expect(statusOf(timer)).toBe('ready')
    expect(timer.left).toBe(25 * MIN)
  })

  it('a laptop that slept for hours finds the same place as one that stayed awake', () => {
    const asleep = elapse(running(), 9 * 60 * MIN, L)
    const awake = elapse(elapse(running(), 26 * MIN, L).timer, 9 * 60 * MIN - 26 * MIN, L)
    expect(asleep.timer).toEqual(awake.timer)
    expect(statusOf(asleep.timer)).toBe('ready')
  })

  it('takes the long break after the fourth focus block, then starts over at block 1', () => {
    let timer = initialTimer(L)
    for (let block = 1; block <= 3; block++) {
      timer = elapse(start(timer), 30 * MIN, L).timer
      expect(timer).toMatchObject({ phase: 'focus', block: block + 1 })
    }
    const afterFocus = elapse(start(timer), 25 * MIN, L).timer
    expect(afterFocus).toMatchObject({ phase: 'long', block: 4, total: 15 * MIN })
    const afterLong = elapse(afterFocus, 15 * MIN, L).timer
    expect(afterLong).toMatchObject({ phase: 'focus', block: 1 })
    expect(statusOf(afterLong)).toBe('ready')
  })

  it('never ends a phase early, and ends it exactly at zero', () => {
    const t = running()
    expect(elapse(t, 25 * MIN - 1, L).ended).toEqual([])
    expect(elapse(t, 25 * MIN, L).ended).toEqual([{ phase: 'focus', ago: 0 }])
  })

  it('the same amount of time in one step or in many gives the same timer', () => {
    let stepped = running()
    for (let i = 0; i < 31; i++) stepped = elapse(stepped, MIN, L).timer
    expect(stepped).toEqual(elapse(running(), 31 * MIN, L).timer)
  })
})

describe('presses', () => {
  it('skip moves to the next phase, waiting; skipping at zero left works the same', () => {
    const skipped = skip(running(), L)
    expect(skipped).toMatchObject({ phase: 'short', block: 1, seq: 2, running: false, auto: false })
    expect(skip(skipped, L)).toMatchObject({ phase: 'focus', block: 2 })
    const atZero: Timer = { ...running(), left: 0 }
    expect(skip(atZero, L)).toMatchObject({ phase: 'short', seq: 2 })
  })

  it('reset goes back to the first focus block, waiting, also while paused', () => {
    const later = pause(elapse(running(), 40 * MIN, L).timer)
    const back = reset(later, L)
    expect(back).toMatchObject({ phase: 'focus', block: 1, running: false, left: 25 * MIN })
    expect(back.seq).toBe(later.seq + 1)
  })

  it('starting a running timer or pausing a paused one changes nothing', () => {
    const t = running()
    expect(start(t)).toBe(t)
    const paused = pause(t)
    expect(pause(paused)).toBe(paused)
  })

  it('a phase number never passes the limit: it starts over instead', () => {
    const edge: Timer = { ...initialTimer(L), seq: MAX_SEQ }
    expect(reset(edge, L).seq).toBe(1)
    expect(skip(edge, L).seq).toBe(1)
    expect(elapse(start(edge), 25 * MIN, L).timer.seq).toBe(1)
  })
})

describe('new lengths', () => {
  it('reach a waiting phase at once and a running one only after it', () => {
    const lengths: Lengths = { ...L, focus: 50, short: 10 }
    expect(withLengths(initialTimer(L), lengths).total).toBe(50 * MIN)
    const t = running()
    expect(withLengths(t, lengths)).toBe(t)
    expect(elapse(t, 25 * MIN, lengths).timer.total).toBe(10 * MIN)
  })

  it('leave a paused phase and a break that began by itself as they were', () => {
    const lengths: Lengths = { ...L, focus: 50, short: 10 }
    const paused = pause(elapse(running(), 5 * MIN, L).timer)
    expect(withLengths(paused, lengths)).toBe(paused)
    const inBreak = elapse(running(), 26 * MIN, L).timer
    expect(withLengths(inBreak, lengths)).toBe(inBreak)
    expect(inBreak.total).toBe(5 * MIN)
  })

  it('a lowered block count cannot leave the block past the long break', () => {
    const lengths: Lengths = { ...L, every: 2 }
    const late: Timer = { ...initialTimer(L), block: 4 }
    expect(skip(late, lengths)).toMatchObject({ phase: 'long', block: 2 })
  })
})

describe('reading a stored timer', () => {
  const good = running()

  it('takes a valid one', () => {
    expect(parseTimer(JSON.parse(JSON.stringify(good)))).toEqual(good)
  })

  it('refuses anything else', () => {
    for (const bad of [
      null,
      'x',
      4,
      [],
      {},
      { ...good, phase: 'nap' },
      { ...good, seq: 0 },
      { ...good, seq: 1.5 },
      { ...good, seq: MAX_SEQ + 1 },
      { ...good, seq: Number.MAX_SAFE_INTEGER },
      { ...good, block: 9 },
      { ...good, total: 10 },
      { ...good, total: 1e12 },
      { ...good, left: -1 },
      { ...good, left: good.total + 1 },
      { ...good, left: 'a' },
      { ...good, running: 'yes' },
      { ...good, auto: 1 },
    ]) {
      expect(parseTimer(bad), JSON.stringify(bad)).toBeNull()
    }
  })
})
