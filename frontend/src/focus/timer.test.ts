import { describe, expect, it } from 'vitest'
import {
  DEFAULT_LENGTHS,
  LIMITS,
  clampLengths,
  newer,
  formatClock,
  initialTimer,
  parseTimer,
  pause,
  remaining,
  reset,
  settle,
  skip,
  spokenLeft,
  start,
  statusOf,
  withLengths,
  type Lengths,
  type Timer,
} from './timer.ts'

const MIN = 60_000
const T0 = 1_800_000_000_000
const L = DEFAULT_LENGTHS

function run(timer: Timer, now = T0): Timer {
  return start(timer, now)
}

describe('lengths', () => {
  it('defaults to 25, 5, 15 after 4', () => {
    expect(L).toEqual({ focus: 25, short: 5, long: 15, every: 4 })
  })

  it('keeps every length within its bounds and whole', () => {
    expect(clampLengths({ focus: 1, short: 99, long: 0, every: 100 })).toEqual({ focus: LIMITS.focus.min, short: LIMITS.short.max, long: LIMITS.long.min, every: LIMITS.every.max })
    expect(clampLengths({ focus: 24.6 }).focus).toBe(25)
  })

  it('takes the default for anything that is not a number', () => {
    expect(clampLengths({ focus: 'x', short: NaN, long: Infinity, every: null })).toEqual(L)
    expect(clampLengths({})).toEqual(L)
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

  it('says what is left in whole minutes, rounded up', () => {
    expect(spokenLeft(24 * MIN + 1000)).toBe('25 minutes left')
    expect(spokenLeft(61_000)).toBe('2 minutes left')
    expect(spokenLeft(60_000)).toBe('1 minute left')
    expect(spokenLeft(59_000)).toBe('less than a minute left')
  })
})

describe('starting, pausing and resuming', () => {
  it('waits for Start, runs by its end time and pauses with what is left', () => {
    const ready = initialTimer(L)
    expect(statusOf(ready)).toBe('ready')
    expect(remaining(ready, T0)).toBe(25 * MIN)
    const running = run(ready)
    expect(statusOf(running)).toBe('running')
    expect(running.endsAt).toBe(T0 + 25 * MIN)
    expect(remaining(running, T0 + 10 * MIN)).toBe(15 * MIN)
    const paused = pause(running, T0 + 10 * MIN)
    expect(statusOf(paused)).toBe('paused')
    // Time passes while paused: nothing is lost or gained.
    expect(remaining(paused, T0 + 3 * 60 * MIN)).toBe(15 * MIN)
    const resumed = start(paused, T0 + 3 * 60 * MIN)
    expect(remaining(resumed, T0 + 3 * 60 * MIN + 5 * MIN)).toBe(10 * MIN)
  })

  it('starting a running timer or pausing a paused one changes nothing', () => {
    const running = run(initialTimer(L))
    expect(start(running, T0 + 5000)).toBe(running)
    const paused = pause(running, T0 + 5000)
    expect(pause(paused, T0 + 9000)).toBe(paused)
  })
})

describe('phases', () => {
  it('a focus phase hands over to its break, which runs at once from the moment focus ended', () => {
    const running = run(initialTimer(L))
    const { timer, ended } = settle(running, T0 + 25 * MIN + 2000, L)
    expect(ended).toEqual([{ phase: 'focus', at: T0 + 25 * MIN }])
    expect(timer.phase).toBe('short')
    expect(statusOf(timer)).toBe('running')
    expect(timer.endsAt).toBe(T0 + 30 * MIN)
    expect(timer.seq).toBe(2)
  })

  it('a break that ends leaves the next focus phase waiting for Start', () => {
    const { timer, ended } = settle(run(initialTimer(L)), T0 + 30 * MIN, L)
    expect(ended.map((entry) => entry.phase)).toEqual(['focus', 'short'])
    expect(timer.phase).toBe('focus')
    expect(timer.block).toBe(2)
    expect(statusOf(timer)).toBe('ready')
    expect(remaining(timer, T0 + 30 * MIN)).toBe(25 * MIN)
  })

  it('a laptop that slept for hours finds the same place as one that stayed awake', () => {
    const asleep = settle(run(initialTimer(L)), T0 + 9 * 60 * MIN, L)
    const awake = settle(settle(run(initialTimer(L)), T0 + 26 * MIN, L).timer, T0 + 9 * 60 * MIN, L)
    expect(asleep.timer).toEqual(awake.timer)
    expect(statusOf(asleep.timer)).toBe('ready')
  })

  it('takes the long break after the fourth focus block, then starts over at block 1', () => {
    let timer = initialTimer(L)
    let now = T0
    for (let block = 1; block <= 3; block++) {
      timer = run(timer, now)
      now += 30 * MIN
      timer = settle(timer, now, L).timer
      expect(timer).toMatchObject({ phase: 'focus', block: block + 1 })
    }
    timer = run(timer, now)
    const afterFocus = settle(timer, now + 25 * MIN, L).timer
    expect(afterFocus).toMatchObject({ phase: 'long', block: 4 })
    expect(afterFocus.total).toBe(15 * MIN)
    const afterLong = settle(afterFocus, now + 40 * MIN, L).timer
    expect(afterLong).toMatchObject({ phase: 'focus', block: 1 })
    expect(statusOf(afterLong)).toBe('ready')
  })

  it('never ends a phase early, and a paused phase never ends', () => {
    const running = run(initialTimer(L))
    expect(settle(running, T0 + 25 * MIN - 1, L)).toEqual({ timer: running, ended: [] })
    const paused = pause(running, T0 + MIN)
    expect(settle(paused, T0 + 99 * 60 * MIN, L).ended).toEqual([])
  })

  it('settling twice gives the same answer, so two tabs agree and nothing counts twice', () => {
    const running = run(initialTimer(L))
    const once = settle(running, T0 + 40 * MIN, L)
    const again = settle(once.timer, T0 + 40 * MIN, L)
    expect(again.ended).toEqual([])
    expect(again.timer).toEqual(once.timer)
    const otherTab = settle(running, T0 + 40 * MIN + 500, L)
    expect(otherTab.timer).toEqual(once.timer)
  })
})

describe('a clock that jumps', () => {
  it('forward ends the phase, as sleep does', () => {
    const { ended } = settle(run(initialTimer(L)), T0 + 24 * 60 * MIN, L)
    expect(ended[0]?.phase).toBe('focus')
  })

  it('back never makes a phase longer than it was set, and never stalls it', () => {
    const running = run(initialTimer(L))
    // An hour back: what is left is capped at the phase's own length.
    const back = T0 - 60 * MIN
    expect(remaining(running, back)).toBe(25 * MIN)
    const { timer, ended } = settle(running, back, L)
    expect(ended).toEqual([])
    expect(timer.endsAt).toBe(back + 25 * MIN)
    // From there it counts down normally.
    expect(remaining(timer, back + 5 * MIN)).toBe(20 * MIN)
    expect(settle(timer, back + 25 * MIN, L).ended).toHaveLength(1)
  })

  it('a small step back leaves the phase alone', () => {
    const running = run(initialTimer(L))
    const now = T0 + 10 * MIN
    expect(settle(running, now - 3000, L)).toEqual({ timer: running, ended: [] })
    expect(remaining(running, now - 3000)).toBe(15 * MIN + 3000)
  })
})

describe('a timer only moves forward', () => {
  it('orders states by phase first, then by change within it', () => {
    const a = run(initialTimer(L))
    expect(newer(a, initialTimer(L))).toBe(true)
    expect(newer(initialTimer(L), a)).toBe(false)
    expect(newer(a, a)).toBe(false)
    expect(newer(skip(initialTimer(L), L, T0), a)).toBe(true)
  })

  it('every press is a later state; a derived rollover is the same state in every tab', () => {
    const running = run(initialTimer(L))
    const paused = pause(running, T0 + MIN)
    expect(newer(paused, running)).toBe(true)
    expect(newer(start(paused, T0 + 2 * MIN), paused)).toBe(true)
    const a = settle(running, T0 + 26 * MIN, L).timer
    const b = settle(running, T0 + 26 * MIN + 700, L).timer
    expect(a).toEqual(b)
    expect(newer(a, running)).toBe(true)
    expect(a).toMatchObject({ auto: true, since: T0 + 25 * MIN })
  })

  it('a clock set back that moves the end of a phase makes a later state of that phase', () => {
    const running = run(initialTimer(L))
    const moved = settle(running, T0 - 60 * MIN, L).timer
    expect(newer(moved, running)).toBe(true)
  })

  it('a press is not a handover: skip and reset are told by their own words, not as a phase that ran out', () => {
    expect(skip(run(initialTimer(L)), L, T0 + 5).auto).toBe(false)
    expect(reset(run(initialTimer(L)), L, T0 + 5)).toMatchObject({ auto: false, since: T0 + 5 })
  })
})

describe('skip, reset and lengths', () => {
  it('skip moves to the next phase, waiting', () => {
    const skipped = skip(run(initialTimer(L)), L, T0)
    expect(skipped).toMatchObject({ phase: 'short', block: 1, seq: 2 })
    expect(statusOf(skipped)).toBe('ready')
    expect(skip(skipped, L, T0)).toMatchObject({ phase: 'focus', block: 2 })
  })

  it('reset goes back to the first focus block, waiting, as a new phase', () => {
    const later = settle(run(initialTimer(L)), T0 + 61 * MIN, L).timer
    const back = reset(later, L, T0)
    expect(back).toMatchObject({ phase: 'focus', block: 1, endsAt: null })
    expect(back.seq).toBeGreaterThan(later.seq)
  })

  it('new lengths reach a waiting phase at once and a running one only after it', () => {
    const lengths: Lengths = { ...L, focus: 50, short: 10 }
    expect(withLengths(initialTimer(L), lengths).total).toBe(50 * MIN)
    const running = run(initialTimer(L))
    expect(withLengths(running, lengths)).toBe(running)
    const after = settle(running, T0 + 25 * MIN, lengths).timer
    expect(after.total).toBe(10 * MIN)
  })

  it('a lowered block count cannot leave the block past the long break', () => {
    const lengths: Lengths = { ...L, every: 2 }
    const late: Timer = { ...initialTimer(L), block: 4 }
    expect(skip(late, lengths, T0)).toMatchObject({ phase: 'long', block: 2 })
  })
})

describe('reading a stored timer', () => {
  const good = initialTimer(L)

  it('takes a valid one, running or not', () => {
    expect(parseTimer(JSON.parse(JSON.stringify(good)))).toEqual(good)
    const running = run(good)
    expect(parseTimer(JSON.parse(JSON.stringify(running)))).toEqual(running)
  })

  it('refuses anything else', () => {
    for (const bad of [null, 'x', 4, [], {}, { ...good, phase: 'nap' }, { ...good, seq: 0 }, { ...good, seq: 1.5 }, { ...good, block: 9 }, { ...good, total: 10 }, { ...good, total: 1e12 }, { ...good, left: -1 }, { ...good, left: good.total + 1 }, { ...good, left: 'a' }, { ...good, endsAt: 'soon' }, { ...good, endsAt: -4 }, { ...good, endsAt: Infinity }]) {
      expect(parseTimer(bad), JSON.stringify(bad)).toBeNull()
    }
  })
})
