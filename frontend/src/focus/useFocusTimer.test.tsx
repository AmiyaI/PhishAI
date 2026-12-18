// The timer of a tab, with the clocks and the tab's storage replaced: a wall clock and a monotonic
// clock the test moves separately (a clock set back, a sleep during which only the wall clock moves),
// and a storage whose reads or writes can be refused.
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { keepSoundSettingsOf } from '../reward/sound/soundStore.ts'
import { focusKeys, readSnapshot } from './storage.ts'
import { DEFAULT_LENGTHS } from './timer.ts'
import { CHECKPOINT_MS, useFocusTimer, type Clocks } from './useFocusTimer.ts'

type Hook = ReturnType<typeof mount>['result']

const MIN = 60_000
const OWNER = 'sub-learner'
const keys = focusKeys(OWNER)

type Clock = { mono: number; wall: number }
function clocksOf(c: Clock): Clocks {
  return { mono: () => c.mono, wall: () => c.wall }
}

type Fake = Pick<Storage, 'getItem' | 'setItem'> & { failReads: boolean; failWrites: boolean; data: Map<string, string> }
function fakeStorage(): Fake {
  const data = new Map<string, string>()
  const storage: Fake = {
    failReads: false,
    failWrites: false,
    data,
    getItem: (key) => {
      if (storage.failReads) throw new DOMException('blocked', 'SecurityError')
      return data.get(key) ?? null
    },
    setItem: (key, value) => {
      if (storage.failWrites) throw new DOMException('full', 'QuotaExceededError')
      data.set(key, value)
    },
  }
  return storage
}

let clock: Clock
beforeEach(() => {
  clock = { mono: 5_000, wall: 1_800_000_000_000 }
})
afterEach(() => {
  vi.restoreAllMocks()
})

function mount(options: { storage?: Fake; owner?: string; chime?: () => void; clock?: Clock } = {}) {
  const chime = options.chime ?? vi.fn()
  const storage = options.storage ?? fakeStorage()
  const view = renderHook(() => useFocusTimer(options.owner ?? OWNER, chime, { clocks: clocksOf(options.clock ?? clock), storage }))
  return { ...view, chime, storage }
}

/** Time passes: the clocks move (by default together), and the tab looks, as a page shown again, or its next tick, does. */
function pass(ms: number, moved: Partial<Clock> = {}, c: Clock = clock) {
  c.mono += moved.mono ?? ms
  c.wall += moved.wall ?? ms
  act(() => {
    window.dispatchEvent(new Event('focus'))
  })
}
const press = (change: () => void) => {
  act(change)
}
const seconds = (left: number) => Math.ceil(left / 1000)

describe('a tab’s timer', () => {
  it('starts waiting with the default lengths, and does not move until Start', () => {
    const { result } = mount()
    expect(result.current.status).toBe('ready')
    expect(result.current.left).toBe(25 * MIN)
    expect(result.current.lengths).toEqual(DEFAULT_LENGTHS)
    pass(10 * MIN)
    expect(result.current.left).toBe(25 * MIN)
  })

  it('counts down by the time that passed, in one step or many (a throttled tab)', () => {
    const a = mount()
    press(() => {
      a.result.current.startTimer()
    })
    pass(7 * MIN)
    expect(a.result.current.left).toBe(18 * MIN)
    const b = mount({ clock: (clock = { ...clock }) })
    press(() => {
      b.result.current.startTimer()
    })
    for (let i = 0; i < 7; i++) pass(MIN)
    expect(b.result.current.left).toBe(18 * MIN)
  })

  it('pauses with what is left and resumes from it', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(10 * MIN)
    press(() => {
      result.current.pauseTimer()
    })
    pass(5 * MIN)
    expect(result.current.status).toBe('paused')
    expect(result.current.left).toBe(15 * MIN)
    press(() => {
      result.current.startTimer()
    })
    pass(MIN)
    expect(result.current.left).toBe(14 * MIN)
  })
})

describe('the two clocks', () => {
  it('a wall clock set back adds no time: what is left only goes down, by the time the monotonic clock saw', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(10 * MIN)
    const before = result.current.left
    pass(1000, { wall: -60 * MIN })
    expect(result.current.left).toBe(before - 1000)
    // And on from there, wall clock normal again.
    pass(60_000)
    expect(result.current.left).toBe(before - 61_000)
  })

  it('a wall clock set back an hour, again and again, never makes it longer, and never holds it still', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    let last = result.current.left
    for (let i = 0; i < 100; i++) {
      pass(10_000, { wall: -60 * MIN })
      expect(result.current.left).toBeLessThan(last)
      last = result.current.left
    }
    expect(result.current.left).toBe(25 * MIN - 1_000_000)
  })

  it('a phase that is over does not come back when the wall clock is set back', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(26 * MIN)
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    const said = result.current.said
    pass(1000, { wall: -20 * MIN })
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(result.current.said).toBe(said)
  })

  it('a laptop that slept (only the wall clock moved) finds the phase over, as time that passed', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(1000, { wall: 40 * MIN })
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    expect(result.current.status).toBe('ready')
  })

  it('a wall clock set forward counts as time passed, as a sleep does', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(1000, { wall: 10 * MIN })
    expect(result.current.left).toBe(15 * MIN)
  })
})

describe('phases ending', () => {
  it('hands over to the break by itself: told once, one chime, nothing asked', () => {
    const { result, chime } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(25 * MIN + 2000)
    expect(result.current.timer).toMatchObject({ phase: 'short', running: true })
    expect(result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    expect(chime).toHaveBeenCalledTimes(1)
    pass(MIN)
    expect(chime).toHaveBeenCalledTimes(1)
  })

  it('tells a phase that ended while the laptop slept, but does not ring it late', () => {
    const { result, chime } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(1000, { wall: 27 * MIN })
    expect(result.current.said).toContain('Short break started')
    expect(chime).not.toHaveBeenCalled()
  })

  it('leaves the next focus block waiting after a break, and says so', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(25 * MIN + 100)
    pass(5 * MIN)
    expect(result.current.status).toBe('ready')
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    expect(result.current.said).toBe('Break over. Focus is ready, 25 minutes. Press Start when you are.')
  })

  it('a Pause just past a boundary, before any tick, says what is true: the phase that ran out, and the break now paused', () => {
    const { result, chime } = mount()
    press(() => {
      result.current.startTimer()
    })
    clock.mono += 25 * MIN + 100
    clock.wall += 25 * MIN + 100
    press(() => {
      result.current.pauseTimer()
    })
    expect(result.current.status).toBe('paused')
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(result.current.said).toBe('Focus finished. Short break paused, 5 minutes left.')
    expect(chime).toHaveBeenCalledTimes(1)
  })

  it('skip and reset say where they left the timer, also from a pause', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(MIN)
    press(() => {
      result.current.pauseTimer()
    })
    press(() => {
      result.current.skipPhase()
    })
    expect(result.current.said).toBe('Short break is ready, 5 minutes.')
    expect(result.current.status).toBe('ready')
    press(() => {
      result.current.resetTimer()
    })
    expect(result.current.said).toBe('Timer reset. Focus is ready, 25 minutes.')
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 1, seq: 3 })
  })
})

describe('a reload', () => {
  it('finds its place in the middle of a phase, by the wall clock since it was last changed', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    clock.wall += 4 * MIN
    clock.mono = 3
    const second = mount({ storage: first.storage })
    expect(second.result.current.status).toBe('running')
    expect(second.result.current.left).toBe(21 * MIN)
  })

  it('finds a paused timer as it was, however long it was closed', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    pass(5 * MIN)
    press(() => {
      first.result.current.pauseTimer()
    })
    first.unmount()
    clock.wall += 99 * 60 * MIN
    const second = mount({ storage: first.storage })
    expect(second.result.current.status).toBe('paused')
    expect(second.result.current.left).toBe(20 * MIN)
  })

  it('after the phase ended while it was closed: the next focus block waits, and nothing is told or rung', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    clock.wall += 40 * MIN
    const second = mount({ storage: first.storage })
    expect(second.result.current).toMatchObject({ status: 'ready', said: '' })
    expect(second.result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    expect(second.chime).not.toHaveBeenCalled()
  })

  it('THE ONE LIMIT: a wall clock set back while the page was closed counts as no time having passed', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    pass(10 * MIN)
    press(() => {
      first.result.current.pauseTimer()
    })
    press(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    clock.wall -= 60 * MIN
    const second = mount({ storage: first.storage })
    expect(second.result.current.left).toBe(15 * MIN)
    pass(MIN)
    expect(second.result.current.left).toBe(14 * MIN)
  })

  it('starts afresh from garbage in storage', () => {
    const storage = fakeStorage()
    storage.data.set(keys.timer, '{"timer":"nap"')
    expect(mount({ storage }).result.current.status).toBe('ready')
    storage.data.set(keys.timer, JSON.stringify({ timer: { seq: 1, phase: 'focus', block: 1, total: 1_500_000, left: 'lots', running: true, auto: false }, savedAt: clock.wall }))
    expect(mount({ storage }).result.current.left).toBe(25 * MIN)
  })
})

describe('storage that is not there', () => {
  it('works with the tab’s storage refusing everything, and says it could not keep the timer', () => {
    const storage = fakeStorage()
    storage.failReads = true
    storage.failWrites = true
    const { result } = mount({ storage })
    press(() => {
      result.current.startTimer()
    })
    pass(5000)
    expect(result.current.status).toBe('running')
    expect(result.current.left).toBe(25 * MIN - 5000)
    expect(result.current.timerSaved).toBe(false)
  })

  it('works with the preferences’ storage refusing everything too: the defaults, and a length held in this tab', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const { result } = mount()
    expect(result.current.lengths).toEqual(DEFAULT_LENGTHS)
    press(() => {
      result.current.setLength('focus', 40)
    })
    expect(result.current.lengths.focus).toBe(40)
    expect(result.current.left).toBe(40 * MIN)
    expect(result.current.lengthsSaved).toBe(false)
  })
})

describe('lengths', () => {
  it('reach a waiting phase at once, and each is written alone', () => {
    const { result } = mount()
    press(() => {
      result.current.setLength('focus', 50)
    })
    expect(result.current.left).toBe(50 * MIN)
    expect(window.localStorage.getItem(keys.length.focus)).toBe('50')
    expect(window.localStorage.getItem(keys.length.short)).toBeNull()
    expect(window.localStorage.getItem(keys.length.every)).toBeNull()
  })

  it('leave a running phase as it was, and reach the one after it', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(MIN)
    press(() => {
      result.current.setLength('focus', 50)
      result.current.setLength('short', 10)
    })
    expect(result.current.timer.total).toBe(25 * MIN)
    expect(result.current.left).toBe(24 * MIN)
    pass(24 * MIN)
    expect(result.current.timer).toMatchObject({ phase: 'short', total: 10 * MIN })
  })

  it('leave a break that began by itself as it was (4 minutes left stays 4, not 9), and reach the next one', () => {
    const { result } = mount()
    press(() => {
      result.current.startTimer()
    })
    pass(26 * MIN)
    const said = result.current.said
    press(() => {
      result.current.setLength('short', 10)
    })
    expect(result.current.timer.total).toBe(5 * MIN)
    expect(seconds(result.current.left)).toBe(4 * 60)
    expect(result.current.said).toBe(said)
    pass(4 * MIN)
    press(() => {
      result.current.startTimer()
    })
    pass(25 * MIN)
    expect(result.current.timer).toMatchObject({ phase: 'short', total: 10 * MIN })
  })

  it('a refused write holds in this tab, then is written with the next change, the others untouched', () => {
    const { result } = mount()
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    press(() => {
      result.current.setLength('focus', 40)
    })
    expect(result.current.lengths.focus).toBe(40)
    expect(result.current.lengthsSaved).toBe(false)
    set.mockRestore()
    press(() => {
      result.current.setLength('short', 9)
    })
    expect(result.current.lengthsSaved).toBe(true)
    expect(window.localStorage.getItem(keys.length.focus)).toBe('40')
    expect(window.localStorage.getItem(keys.length.short)).toBe('9')
  })
})

describe('a press at a boundary says what is true of the state it leaves', () => {
  /** The clocks move with no tick between, then the press. */
  function crossThenPress(ms: number, press_: (hook: Hook) => void) {
    const view = mount()
    press(() => {
      view.result.current.startTimer()
    })
    clock.mono += ms
    clock.wall += ms
    press(() => {
      press_(view.result)
    })
    return view
  }

  it.each([
    ['exactly at the end', 25 * MIN],
    ['100 ms past it', 25 * MIN + 100],
  ])('Pause %s: the break is paused, said as paused (never as started)', (_name, ms) => {
    const { result, chime } = crossThenPress(ms, (hook) => {
      hook.current.pauseTimer()
    })
    expect(result.current.timer).toMatchObject({ phase: 'short', running: false })
    expect(result.current.said).toBe('Focus finished. Short break paused, 5 minutes left.')
    expect(chime).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['exactly at the end', 25 * MIN],
    ['100 ms past it', 25 * MIN + 100],
  ])('Start %s of a focus phase: the break goes on, said as started', (_name, ms) => {
    const { result } = crossThenPress(ms, (hook) => {
      hook.current.startTimer()
    })
    expect(result.current.timer).toMatchObject({ phase: 'short', running: true })
    expect(result.current.said).toBe('Focus finished. Short break started, 5 minutes.')
  })

  it.each([
    ['exactly at the end', 30 * MIN],
    ['100 ms past it', 30 * MIN + 100],
  ])('Start %s of a break: the next focus block runs, said as started and not as waiting', (_name, ms) => {
    const { result } = crossThenPress(ms, (hook) => {
      hook.current.startTimer()
    })
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 2, running: true })
    expect(result.current.said).toBe('Break over. Focus started, 25 minutes.')
  })

  it('Pause across an expired break leaves the next focus block waiting, said as waiting', () => {
    const { result } = crossThenPress(30 * MIN + 100, (hook) => {
      hook.current.pauseTimer()
    })
    expect(result.current.timer).toMatchObject({ phase: 'focus', running: false })
    // (Said once for the end and once for the press, the same words: the region repeats them with a trailing no-break space.)
    expect(result.current.said.trim()).toBe('Break over. Focus is ready, 25 minutes. Press Start when you are.')
  })
})

describe('a checkpoint of what the tab has seen', () => {
  it('a reload never gives back time already used, even after the wall clock was set back in the page', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    // Ten minutes by the monotonic clock while the wall clock went back an hour: the tab shows 15.
    pass(10 * MIN, { wall: -60 * MIN })
    expect(first.result.current.left).toBe(15 * MIN)
    // The page is hidden, then killed.
    const state = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden')
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    state.mockRestore()
    first.unmount()
    clock.mono = 7
    const second = mount({ storage: first.storage })
    expect(second.result.current.left).toBe(15 * MIN)
    pass(MIN)
    expect(second.result.current.left).toBe(14 * MIN)
  })

  it('a page that is leaving writes a checkpoint (pagehide)', () => {
    const first = mount()
    press(() => {
      first.result.current.startTimer()
    })
    pass(4 * MIN, { wall: -30 * MIN })
    act(() => {
      window.dispatchEvent(new Event('pagehide'))
    })
    expect(readSnapshot(keys, first.storage)?.timer.left).toBe(21 * MIN)
  })

  it('while it runs, a checkpoint is written now and then, so a page that dies unhidden loses at most that interval', () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'] })
    try {
      const first = mount()
      press(() => {
        first.result.current.startTimer()
      })
      expect(readSnapshot(keys, first.storage)?.timer.left).toBe(25 * MIN)
      clock.mono += CHECKPOINT_MS
      clock.wall += CHECKPOINT_MS
      act(() => {
        vi.advanceTimersByTime(CHECKPOINT_MS)
      })
      expect(readSnapshot(keys, first.storage)?.timer.left).toBe(25 * MIN - CHECKPOINT_MS)
      // Not at every tick: a second later nothing new has been written.
      clock.mono += 1000
      clock.wall += 1000
      act(() => {
        vi.advanceTimersByTime(1000)
      })
      expect(readSnapshot(keys, first.storage)?.timer.left).toBe(25 * MIN - CHECKPOINT_MS)
      first.unmount()
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('two tabs of one learner', () => {
  it('are independent: a press in one does not change the other, and each has a timer of its own', () => {
    const clockB = { ...clock }
    const a = mount()
    const b = mount({ clock: clockB })
    press(() => {
      a.result.current.startTimer()
    })
    pass(10 * MIN)
    expect(a.result.current.left).toBe(15 * MIN)
    expect(b.result.current.status).toBe('ready')
    pass(0, {}, clockB)
    expect(b.result.current.left).toBe(25 * MIN)
    expect(readSnapshot(keys, b.storage)).toBeNull()
    expect(readSnapshot(keys, a.storage)?.timer.running).toBe(true)
  })

  it('each rings for its own timer', () => {
    const clockB = { ...clock }
    const a = mount()
    const b = mount({ clock: clockB })
    press(() => {
      a.result.current.startTimer()
    })
    press(() => {
      b.result.current.startTimer()
    })
    clock.mono += 25 * MIN + 1000
    clock.wall += 25 * MIN + 1000
    clockB.mono += 25 * MIN + 1000
    clockB.wall += 25 * MIN + 1000
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    expect(a.chime).toHaveBeenCalledTimes(1)
    expect(b.chime).toHaveBeenCalledTimes(1)
  })

  it('share the preferences as plain values: lengths set in one are read by the other at its next press', () => {
    const clockB = { ...clock }
    const a = mount()
    const b = mount({ clock: clockB })
    press(() => {
      a.result.current.setLength('short', 9)
    })
    press(() => {
      b.result.current.skipPhase()
    })
    expect(b.result.current.timer).toMatchObject({ phase: 'short', total: 9 * MIN })
  })
})

describe('lengths edited in two places', () => {
  it.each([
    ['A first', 0],
    ['B first', 1],
  ])('different lengths edited in two tabs from their own rendered values do not clobber each other (%s)', (_name, first) => {
    const clockB = { ...clock }
    const a = mount()
    const b = mount({ clock: clockB })
    const edits = [
      () => {
        a.result.current.setLength('focus', 40)
      },
      () => {
        b.result.current.setLength('short', 9)
      },
    ]
    press(edits[first] ?? (() => undefined))
    press(edits[1 - first] ?? (() => undefined))
    expect(window.localStorage.getItem(keys.length.focus)).toBe('40')
    expect(window.localStorage.getItem(keys.length.short)).toBe('9')
    // Each tab, asked again, reads the others as they now are.
    press(() => {
      a.result.current.setLength('long', 20)
    })
    expect(a.result.current.lengths).toEqual({ focus: 40, short: 9, long: 20, every: 4 })
  })

  it('a phase still waiting takes the lengths as they now are, on return and at Start', () => {
    const { result } = mount()
    expect(result.current.left).toBe(25 * MIN)
    // Another tab changes the focus length.
    window.localStorage.setItem(keys.length.focus, '40')
    pass(1000)
    expect(result.current.lengths.focus).toBe(40)
    expect(result.current.left).toBe(40 * MIN)
    window.localStorage.setItem(keys.length.focus, '30')
    press(() => {
      result.current.startTimer()
    })
    expect(result.current.timer.total).toBe(30 * MIN)
    expect(result.current.left).toBe(30 * MIN)
  })
})

describe('signing out', () => {
  it('closes every writer: a length chosen after the cleanup writes nothing', () => {
    const view = renderHook(() => useFocusTimer(OWNER, vi.fn(), { clocks: clocksOf(clock) }))
    act(() => {
      view.result.current.setLength('focus', 40)
    })
    expect(window.localStorage.getItem(keys.length.focus)).toBe('40')
    keepSoundSettingsOf(null)
    act(() => {
      view.result.current.setLength('short', 9)
      view.result.current.startTimer()
    })
    expect(window.localStorage.getItem(keys.length.short)).toBeNull()
    expect(window.localStorage.getItem(keys.length.focus)).toBeNull()
    expect(readSnapshot(keys)).toBeNull()
  })


  it('clears the tab’s timer, and a new timer for the same learner in the same tab finds nothing', () => {
    const first = renderHook(() => useFocusTimer(OWNER, vi.fn(), { clocks: clocksOf(clock) }))
    act(() => {
      first.result.current.startTimer()
    })
    expect(readSnapshot(keys)?.timer.running).toBe(true)
    first.unmount()
    // A reload would find it...
    clock.wall += MIN
    expect(renderHook(() => useFocusTimer(OWNER, vi.fn(), { clocks: clocksOf(clock) })).result.current.status).toBe('running')
    // ...but not after the learner signed out.
    keepSoundSettingsOf(null)
    const fresh = renderHook(() => useFocusTimer(OWNER, vi.fn(), { clocks: clocksOf(clock) }))
    expect(fresh.result.current.status).toBe('ready')
    expect(fresh.result.current.left).toBe(25 * MIN)
  })

  it('stops the learner’s timer writing after it: nothing of theirs is brought back, and another learner never sees it', () => {
    // The timer under test uses this tab's real sessionStorage, as the app does.
    const view = renderHook(() => useFocusTimer(OWNER, vi.fn(), { clocks: clocksOf(clock) }))
    act(() => {
      view.result.current.startTimer()
    })
    expect(readSnapshot(keys)).not.toBeNull()
    keepSoundSettingsOf('sub-other')
    expect(readSnapshot(keys)).toBeNull()
    // A press in the learner who has gone (still mounted for a moment) writes nothing.
    act(() => {
      view.result.current.pauseTimer()
    })
    expect(readSnapshot(keys)).toBeNull()
    const other = renderHook(() => useFocusTimer('sub-other', vi.fn(), { clocks: clocksOf(clock) }))
    expect(other.result.current.status).toBe('ready')
  })
})
