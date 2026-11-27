import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { focusKeys } from './storage.ts'
import { DEFAULT_LENGTHS } from './timer.ts'
import { useFocusTimer } from './useFocusTimer.ts'

const MIN = 60_000
const T0 = new Date('2026-11-20T09:00:00Z').getTime()
const OWNER = 'sub-learner'
const keys = focusKeys(OWNER)

/** Web Locks as a browser has them (jsdom has none): the holder runs alone, the others wait. */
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

/** Lets the claims for a chime finish. */
async function flush() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
    await Promise.resolve()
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

/** Lets the clock run for `ms`, as a page does: each tick is a render, and the next is set only after it. */
function elapse(ms: number) {
  const end = Date.now() + ms
  while (Date.now() < end) {
    act(() => {
      if (vi.getTimerCount() === 0) vi.setSystemTime(end)
      else vi.advanceTimersToNextTimer()
    })
  }
}

/** Whole seconds left, as the clock shows them. */
function seconds(left: number): number {
  return Math.ceil(left / 1000)
}

function mount(chime = vi.fn()) {
  const view = renderHook(() => useFocusTimer(OWNER, chime))
  return { ...view, chime }
}

/** What another tab writing storage tells this one (the browser fires it in the other tabs only). */
function heard(key: string) {
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key }))
  })
}

describe('the focus timer', () => {
  it('starts waiting, with the default lengths', () => {
    const { result } = mount()
    expect(result.current.status).toBe('ready')
    expect(result.current.left).toBe(25 * MIN)
    expect(result.current.lengths).toEqual(DEFAULT_LENGTHS)
    expect(result.current.persisted).toBe(true)
  })

  it('counts down by the clock, one second at a time', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    expect(result.current.status).toBe('running')
    elapse(3000)
    expect(seconds(result.current.left)).toBe(25 * 60 - 3)
  })

  it('pauses with what is left and resumes from it', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(10_000)
    act(() => {
      result.current.pauseTimer()
    })
    elapse(5 * MIN)
    expect(result.current.status).toBe('paused')
    expect(seconds(result.current.left)).toBe(25 * 60 - 10)
    act(() => {
      result.current.startTimer()
    })
    elapse(1000)
    expect(seconds(result.current.left)).toBe(25 * 60 - 11)
  })

  it('finds the right time after the tab was throttled for minutes: the clock decides, not the ticks', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    // The browser held the tab's timers: the clock moved, no tick ran.
    vi.setSystemTime(T0 + 7 * MIN)
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(result.current.left).toBe(18 * MIN)
  })

  it('finds its place after a reload in the middle of a phase', () => {
    const first = mount()
    act(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    vi.setSystemTime(T0 + 4 * MIN)
    const second = mount()
    expect(second.result.current.status).toBe('running')
    expect(second.result.current.left).toBe(21 * MIN)
  })

  it('a reload after the phase ended finds the break over and the next focus block waiting, and says nothing of it', () => {
    const first = mount()
    act(() => {
      first.result.current.startTimer()
    })
    first.unmount()
    vi.setSystemTime(T0 + 40 * MIN)
    const second = mount()
    expect(second.result.current).toMatchObject({ status: 'ready', said: '' })
    expect(second.result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    expect(second.chime).not.toHaveBeenCalled()
  })

  it('hands over to the break by itself: said once through the live region, one chime, nothing asked', async () => {
    const { result, chime } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(25 * MIN + 100)
    expect(result.current.timer.phase).toBe('short')
    expect(result.current.status).toBe('running')
    expect(result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    await flush()
    expect(chime).toHaveBeenCalledTimes(1)
    // Ticking on does not say or ring it again.
    elapse(60_000)
    await flush()
    expect(chime).toHaveBeenCalledTimes(1)
  })

  it('tells a phase that ended while the laptop slept, but does not ring it late', async () => {
    const { result, chime } = mount()
    act(() => {
      result.current.startTimer()
    })
    vi.setSystemTime(T0 + 27 * MIN)
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(result.current.timer.phase).toBe('short')
    expect(result.current.said).toContain('Short break started')
    await flush()
    expect(chime).not.toHaveBeenCalled()
  })

  it('leaves the next focus block waiting after a break, and says so', () => {
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    elapse(25 * MIN + 100)
    elapse(5 * MIN)
    expect(result.current.status).toBe('ready')
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 2 })
    expect(result.current.said).toBe('Break over. Focus is ready, 25 minutes. Press Start when you are.')
  })

  it('skip and reset say where they left the timer', () => {
    const { result } = mount()
    act(() => {
      result.current.skipPhase()
    })
    expect(result.current.said).toBe('Short break is ready, 5 minutes.')
    act(() => {
      result.current.resetTimer()
    })
    expect(result.current.said).toBe('Timer reset. Focus is ready, 25 minutes.')
    expect(result.current.timer).toMatchObject({ phase: 'focus', block: 1 })
  })

  it('applies new lengths to a waiting phase at once, kept in range, and remembers them', () => {
    const { result } = mount()
    act(() => {
      result.current.setLengths({ ...DEFAULT_LENGTHS, focus: 50, short: 500 })
    })
    expect(result.current.lengths).toMatchObject({ focus: 50, short: 30 })
    expect(result.current.left).toBe(50 * MIN)
    expect(mount().result.current.lengths).toMatchObject({ focus: 50, short: 30 })
  })

  it('starts afresh from a damaged stored timer', () => {
    window.localStorage.setItem(keys.timer, '{"phase":"nap"')
    expect(mount().result.current.status).toBe('ready')
    window.localStorage.setItem(keys.timer, JSON.stringify({ seq: 1, phase: 'focus', block: 1, total: 1500000, left: 'lots', endsAt: null }))
    expect(mount().result.current.left).toBe(25 * MIN)
  })
})

describe('two tabs of one learner', () => {
  it('follow each other: a press in one is the state of both', () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.startTimer()
    })
    heard(keys.timer)
    expect(b.result.current.status).toBe('running')
    elapse(30_000)
    act(() => {
      b.result.current.pauseTimer()
    })
    heard(keys.timer)
    expect(a.result.current.status).toBe('paused')
    expect(a.result.current.left).toBe(b.result.current.left)
  })

  it('the last press wins, and a press acts on the freshest state, not on what the tab last drew', () => {
    const a = mount()
    const b = mount()
    // A starts; B has not heard yet and presses Skip: it acts on the stored (running) state.
    act(() => {
      a.result.current.startTimer()
    })
    act(() => {
      b.result.current.skipPhase()
    })
    heard(keys.timer)
    expect(a.result.current.timer.phase).toBe('short')
    expect(a.result.current.status).toBe('ready')
    expect(b.result.current.timer).toEqual(a.result.current.timer)
  })

  it('both derive the same phase change, and only one rings the chime', async () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.startTimer()
    })
    heard(keys.timer)
    elapse(25 * MIN + 100)
    expect(a.result.current.timer).toEqual(b.result.current.timer)
    expect(a.result.current.timer.phase).toBe('short')
    await flush()
    expect(a.chime.mock.calls.length + b.chime.mock.calls.length).toBe(1)
    // Both said it in their own live regions: a screen reader hears the tab it is in.
    expect(a.result.current.said).toBe(b.result.current.said)
  })

  it('count nothing: a phase derived in both tabs is one phase', () => {
    const a = mount()
    const b = mount()
    act(() => {
      a.result.current.startTimer()
    })
    heard(keys.timer)
    elapse(31 * MIN)
    expect(a.result.current.timer.seq).toBe(3)
    expect(b.result.current.timer.seq).toBe(3)
    expect(a.result.current.timer.block).toBe(2)
  })

  it('another learner on the same browser has a timer of their own', () => {
    const mine = mount()
    act(() => {
      mine.result.current.startTimer()
    })
    const other = renderHook(() => useFocusTimer('sub-someone-else', vi.fn()))
    expect(other.result.current.status).toBe('ready')
  })
})

describe('without storage', () => {
  it('works in this tab and says it cannot keep the timer', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    const { result } = mount()
    act(() => {
      result.current.startTimer()
    })
    expect(result.current.persisted).toBe(false)
    elapse(5000)
    expect(result.current.status).toBe('running')
    expect(seconds(result.current.left)).toBe(25 * 60 - 5)
  })
})
