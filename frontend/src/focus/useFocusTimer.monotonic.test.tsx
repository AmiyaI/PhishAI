// The rule behind the timer: it only moves forward (timer.ts `newer`). Each test here is the
// reproduction of a review finding on #43 (a clock set back, a write that fails, a length changed
// during a break, a press at a boundary, a press on stale lengths).
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { focusKeys } from './storage.ts'
import { DEFAULT_LENGTHS } from './timer.ts'
import { useFocusTimer } from './useFocusTimer.ts'

const MIN = 60_000
const T0 = new Date('2026-11-20T09:00:00Z').getTime()
const OWNER = 'sub-learner'
const keys = focusKeys(OWNER)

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

beforeEach(() => {
  installLocks()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'] })
  vi.setSystemTime(T0)
})
afterEach(() => {
  vi.useRealTimers()
  Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined })
})

function mount(chime = vi.fn()) {
  const view = renderHook(() => useFocusTimer(OWNER, chime))
  return { ...view, chime }
}
type Hook = ReturnType<typeof mount>['result']

function elapse(ms: number) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    act(() => {
      if (vi.getTimerCount() === 0) vi.setSystemTime(end)
      else vi.advanceTimersToNextTimer()
    })
  }
}
const seconds = (left: number) => Math.ceil(left / 1000)
async function flush() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
  })
}
function refresh() {
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}
function heard(key: string) {
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key }))
  })
}

describe('a clock set back', () => {
  it('never brings back a phase that is over: the break stays the break, and is told once', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(26 * MIN)
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    const said = result.current.said
    const before = result.current.left
    vi.setSystemTime(Date.now() - 2 * MIN)
    refresh()
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(result.current.left).toBeLessThanOrEqual(before)
    expect(result.current.said).toBe(said)
  })

  it('never lengthens a phase: what is left stays what it was, and it keeps counting down', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(10 * MIN)
    const before = result.current.left
    expect(seconds(before)).toBe(15 * 60)
    vi.setSystemTime(Date.now() - 60 * MIN)
    refresh()
    expect(result.current.left).toBeLessThanOrEqual(before)
    elapse(60_000)
    expect(result.current.left).toBeLessThanOrEqual(before - 59_000)
  })

  it('never lengthens it again and again: every step back keeps what was left', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(5 * MIN)
    let last = result.current.left
    for (let step = 0; step < 4; step++) {
      vi.setSystemTime(Date.now() - 7 * MIN)
      refresh()
      expect(result.current.left).toBeLessThanOrEqual(last)
      last = result.current.left
      elapse(10_000)
      expect(result.current.left).toBeLessThanOrEqual(last)
      last = result.current.left
    }
  })

  it('a clock set back before a reload, which nothing remembers, holds the phase to its own length and still counts down', () => {
    const first = mount()
    act(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    vi.setSystemTime(T0 - 60 * MIN)
    const second = mount()
    expect(second.result.current.left).toBeLessThanOrEqual(25 * MIN)
    elapse(60_000)
    expect(second.result.current.left).toBeLessThanOrEqual(24 * MIN + 1000)
  })
})

describe('a length changed while a phase is running', () => {
  it('leaves a break that began by itself as it was, and the next break takes the new length', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(26 * MIN)
    const said = result.current.said
    act(() => {
      result.current.setLengths({ ...DEFAULT_LENGTHS, short: 10 })
    })
    expect(result.current.timer.total).toBe(5 * MIN)
    expect(seconds(result.current.left)).toBeLessThanOrEqual(4 * 60)
    expect(result.current.said).toBe(said)
    elapse(4 * MIN)
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    act(() => {
      result.current.startTimer()
    })
    elapse(25 * MIN + 2000)
    expect(result.current.timer).toMatchObject({ phase: 'short', total: 10 * MIN })
  })
})

describe('a press at a boundary', () => {
  it('just past the end of a phase, before any tick, still tells the phase that ran out, and rings it once', async () => {
    const { result, chime } = mount()
    act(() => {
      result.current.startTimer()
    })
    vi.setSystemTime(T0 + 25 * MIN + 100)
    act(() => {
      result.current.pauseTimer()
    })
    expect(result.current.status).toBe('paused')
    expect(result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    await flush()
    expect(chime).toHaveBeenCalledTimes(1)
  })
})

describe('a press on lengths another tab changed', () => {
  it('takes the lengths in storage now, before the storage event has arrived', () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.setLengths({ ...DEFAULT_LENGTHS, short: 10 })
    })
    act(() => {
      b.result.current.skipPhase()
    })
    expect(b.result.current.timer).toMatchObject({ phase: 'short', total: 10 * MIN })
    heard(keys.lengths)
    expect(b.result.current.lengths.short).toBe(10)
  })
})

describe('a write that fails', () => {
  /** Reads work, writes throw: the usual quota error. */
  function failWrites() {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
  }
  const returned = () => {
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
  }

  const presses: [string, (r: Hook) => void, (r: Hook) => void][] = [
    [
      'pause',
      (r) => {
        r.current.pauseTimer()
      },
      (r) => {
        expect(r.current.status).toBe('paused')
      },
    ],
    [
      'skip',
      (r) => {
        r.current.skipPhase()
      },
      (r) => {
        expect(r.current.timer).toMatchObject({ phase: 'short', seq: 2 })
        expect(r.current.status).toBe('ready')
      },
    ],
    [
      'reset',
      (r) => {
        r.current.resetTimer()
      },
      (r) => {
        expect(r.current.status).toBe('ready')
        expect(r.current.left).toBe(25 * MIN)
        expect(r.current.timer.seq).toBe(2)
      },
    ],
    [
      'set lengths',
      (r) => {
        r.current.setLengths({ ...DEFAULT_LENGTHS, focus: 40, short: 9 })
      },
      (r) => {
        expect(r.current.lengths).toMatchObject({ focus: 40, short: 9 })
        expect(r.current.status).toBe('running')
      },
    ],
  ]

  it.each(presses)('does not undo a press of %s: this page keeps what the learner did, and says it could not save', (_name, press, expectState) => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(10 * MIN)
    failWrites()
    act(() => {
      press(result)
    })
    expectState(result)
    expect(result.current.persisted).toBe(false)
    returned()
    elapse(5000)
    returned()
    refresh()
    expectState(result)
  })

  it('does not let the older stored copy start a paused timer again', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(10 * MIN)
    failWrites()
    act(() => {
      result.current.pauseTimer()
    })
    const left = result.current.left
    returned()
    elapse(30_000)
    returned()
    expect(result.current.status).toBe('paused')
    expect(result.current.left).toBe(left)
  })

  it('stores the page state again as soon as storage takes writes, and says so no more', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    failWrites()
    act(() => {
      result.current.pauseTimer()
    })
    expect(result.current.persisted).toBe(false)
    vi.restoreAllMocks()
    returned()
    expect(result.current.persisted).toBe(true)
    expect(JSON.parse(window.localStorage.getItem(keys.timer) ?? '{}')).toMatchObject({ endsAt: null })
  })
})

describe('the chime', () => {
  it('rings in one tab only when two derive the end of the same phase at once', async () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.startTimer()
    })
    heard(keys.timer)
    elapse(25 * MIN + 100)
    await flush()
    expect(a.chime.mock.calls.length + b.chime.mock.calls.length).toBe(1)
  })

  it('does not ring when the claim cannot be made (storage refuses it), but still tells the phase', async () => {
    const { result, chime } = mount()
    act(() => {
      result.current.startTimer()
    })
    const set = vi.spyOn(Storage.prototype, 'setItem')
    set.mockImplementation((key: string) => {
      if (key === keys.notified) throw new DOMException('full', 'QuotaExceededError')
    })
    elapse(25 * MIN + 100)
    await flush()
    expect(result.current.said).toContain('Short break started')
    expect(chime).not.toHaveBeenCalled()
  })

  it('a tab that only reads the phase another tab settled tells it too, and does not ring again', async () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.startTimer()
    })
    heard(keys.timer)
    vi.setSystemTime(T0 + 25 * MIN + 100)
    // A derives the end first and stores it; B then reads the stored break.
    refresh()
    await flush()
    expect(a.result.current.timer.phase).toBe('short')
    heard(keys.timer)
    expect(b.result.current.timer.phase).toBe('short')
    expect(b.result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    await flush()
    expect(a.chime.mock.calls.length + b.chime.mock.calls.length).toBe(1)
  })
})
