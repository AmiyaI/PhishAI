// The timer shared between tabs, with the interleavings forced: two live hooks on one stored value
// and one lock manager the test orders (src/test/focusEnv.ts). Each test is the reproduction of a
// review finding on #43, run in every order its two sides can take.
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FakeLocks, fakeStorage, tabEnv, type Clock } from '../test/focusEnv.ts'
import { parseShared, type Shared } from './shared.ts'
import { createFocusStore } from './store.ts'
import { DEFAULT_LENGTHS } from './timer.ts'
import { useFocusTimer } from './useFocusTimer.ts'
import { focusKeys } from './storage.ts'

const MIN = 60_000
const T0 = new Date('2026-11-20T09:00:00Z').getTime()
const OWNER = 'sub-learner'
const KEY = focusKeys(OWNER).state

afterEach(() => {
  vi.restoreAllMocks()
})

/** Two tabs of one learner: one storage, one lock manager, one clock. */
function tabs(count = 2, options: { locks?: boolean } = {}) {
  const clock: Clock = { t: T0 }
  const local = fakeStorage()
  const locks = new FakeLocks()
  const made = Array.from({ length: count }, (_, index) => {
    const env = tabEnv({ tab: `tab-${String(index)}`, clock, locks: options.locks === false ? null : locks, local })
    const store = createFocusStore(OWNER, env)
    const chime = vi.fn()
    const view = renderHook(() => useFocusTimer(store, chime))
    return { store, chime, view, result: view.result }
  })
  return { clock, local, locks, made }
}
type Tab = ReturnType<typeof tabs>['made'][number]

async function settled() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0))
    await Promise.resolve()
  })
}
/** Every tab looks again (the tab shown, or the storage event), as a page does. */
async function everyTabLooks() {
  act(() => {
    window.dispatchEvent(new Event('focus'))
  })
  await settled()
}
const stored = (local: ReturnType<typeof fakeStorage>): Shared | null => {
  const text = local.getItem(KEY)
  return text === null ? null : parseShared(JSON.parse(text))
}
const left = (tab: Tab) => tab.result.current.left

describe('a clock set back is held against once, by the first tab to see it', () => {
  it('two tabs, 25 minutes, ten gone, the clock back four: both show 15 minutes, and stay there', async () => {
    const { clock, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 10 * MIN
    await everyTabLooks()
    expect(Math.round(left(a) / MIN)).toBe(15)
    expect(Math.round(left(b) / MIN)).toBe(15)
    clock.t = T0 + 6 * MIN
    await everyTabLooks()
    expect(Math.round(left(a) / MIN)).toBe(15)
    expect(Math.round(left(b) / MIN)).toBe(15)
    // Again, and from the other side: nothing is corrected twice.
    await everyTabLooks()
    await everyTabLooks()
    expect(Math.round(left(a) / MIN)).toBe(15)
    expect(left(a)).toBe(left(b))
  })

  it('three tabs agree to the millisecond', async () => {
    const { clock, made } = tabs(3)
    act(() => {
      made[0]?.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 10 * MIN
    await everyTabLooks()
    clock.t = T0 + 7 * MIN
    await everyTabLooks()
    const times = made.map((tab) => left(tab))
    expect(new Set(times).size).toBe(1)
    expect(times[0]).toBe(15 * MIN)
  })

  it('holds a phase still for at most five minutes however far the clock goes back; the rest adds to what is left', async () => {
    const { clock, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 10 * MIN
    await everyTabLooks()
    clock.t = T0
    await everyTabLooks()
    // Ten back: five held (15 left stays 15 for those five), the other five are given back.
    expect(Math.round(left(a) / MIN)).toBe(20)
    expect(left(a)).toBe(left(b))
    // And a clock that keeps going back adds no more than the phase's own length in all.
    for (let step = 1; step <= 100; step++) {
      clock.t = T0 - step * 10_000
      await everyTabLooks()
    }
    expect(left(a)).toBeLessThanOrEqual(25 * MIN)
    expect(left(a)).toBe(left(b))
  })

  it('never brings back a phase that is over, and is told once', async () => {
    const { clock, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 26 * MIN
    await everyTabLooks()
    expect(a.result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(b.result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    const said = a.result.current.said
    clock.t = T0 + 24 * MIN
    await everyTabLooks()
    expect(a.result.current.timer).toMatchObject({ phase: 'short', seq: 2 })
    expect(b.result.current.timer.phase).toBe('short')
    expect(a.result.current.said).toBe(said)
  })
})

describe('a delayed press cannot overwrite a newer phase', () => {
  it.each([
    ['the Reset is granted first', [1, 0]],
    ['the Pause is granted first', [0, 1]],
  ] as const)('Pause in A and Reset in B, %s: the Reset is never lost', async (_name, order) => {
    const { locks, local, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    // Both presses are made; neither has the lock yet.
    locks.held = true
    act(() => {
      a.result.current.pauseTimer()
      b.result.current.resetTimer()
    })
    expect(locks.queue).toHaveLength(2)
    await act(async () => {
      for (const index of order) {
        // The queue shrinks as grants are made: the first granted is at `index`, the second is then the only one left.
        await locks.grant(index === order[0] ? index : 0)
      }
    })
    await everyTabLooks()
    const state = stored(local)
    expect(state?.timer.seq).toBe(2)
    expect(state?.timer.phase).toBe('focus')
    expect(a.result.current.timer.seq).toBe(2)
    expect(b.result.current.timer.seq).toBe(2)
    expect(a.result.current.status).toBe('ready')
  })

  it('a press granted after the other tab closed acts on what that tab left', async () => {
    const { locks, local, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    locks.held = true
    act(() => {
      a.result.current.pauseTimer()
      b.result.current.resetTimer()
    })
    await act(async () => {
      await locks.grant(1)
    })
    b.view.unmount()
    await act(async () => {
      await locks.release()
    })
    await everyTabLooks()
    expect(stored(local)?.timer.seq).toBe(2)
    expect(a.result.current.timer.seq).toBe(2)
  })
})

describe('the chime is rung once, by the tab whose transaction ended the phase', () => {
  it.each([
    ['A first', 0],
    ['B first', 1],
  ])('both tabs find the end at once, %s: one chime in all', async (_name, first) => {
    const { clock, locks, made } = tabs()
    const [a, b] = made as [Tab, Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 25 * MIN + 2000
    locks.held = true
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    expect(locks.queue).toHaveLength(2)
    await act(async () => {
      await locks.grant(first)
      await locks.grant(0)
    })
    await settled()
    expect(a.chime.mock.calls.length + b.chime.mock.calls.length).toBe(1)
    // Both say it, in their own regions; the stored phase is 2, not 3.
    expect(a.result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    expect(b.result.current.said).toBe('Focus done. Short break started, 5 minutes.')
    expect(a.chime.mock.calls.length).toBe(first === 0 ? 1 : 0)
    expect(parseShared(JSON.parse(made[0]?.store.read() ? JSON.stringify(made[0].store.read()) : 'null'))?.timer.seq).toBe(2)
  })

  it('does not ring a phase that ended long ago (a laptop that woke up), and tells it', async () => {
    const { clock, made } = tabs()
    const [a] = made as [Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 27 * MIN
    await everyTabLooks()
    expect(a.result.current.said).toContain('Short break started')
    expect(made.every((tab) => tab.chime.mock.calls.length === 0)).toBe(true)
  })

  it('a request still waiting when the hook goes is cancelled: nothing is rung, written or brought back', async () => {
    const { clock, locks, local, made } = tabs(1)
    const [a] = made as [Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 25 * MIN + 1000
    locks.held = true
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    expect(locks.queue).toHaveLength(1)
    // Signing out: the hook goes, the account's entries are removed, and only then is the lock released.
    a.view.unmount()
    local.clear()
    await act(async () => {
      await locks.release()
    })
    expect(a.chime).not.toHaveBeenCalled()
    expect(local.keys()).toEqual([])
  })

  it('a transaction already granted when the entry was removed does not bring it back', async () => {
    const { clock, locks, local, made } = tabs(1)
    const [a] = made as [Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    // The sign out's cleanup removes the entry while the tab is still mounted; the next transaction finds it gone.
    local.clear()
    clock.t = T0 + 25 * MIN + 1000
    locks.held = false
    await everyTabLooks()
    expect(a.chime).not.toHaveBeenCalled()
    expect(local.keys()).toEqual([])
  })
})

describe('where the browser has no Web Locks, the timer is the tab’s own', () => {
  it('shares nothing: a press in one tab is not the other, and each rings for its own timer', async () => {
    const clock: Clock = { t: T0 }
    const local = fakeStorage()
    const make = (tab: string) => {
      const store = createFocusStore(OWNER, tabEnv({ tab, clock, locks: null, local, session: fakeStorage() }))
      const chime = vi.fn()
      const view = renderHook(() => useFocusTimer(store, chime))
      return { store, chime, result: view.result }
    }
    const a = make('a')
    const b = make('b')
    expect(a.result.current.shared).toBe(false)
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    expect(a.result.current.status).toBe('running')
    expect(b.result.current.status).toBe('ready')
    // Nothing of it in the shared storage, and each tab is its own sound owner.
    expect(local.keys()).toEqual([])
    expect(a.store.owns()).toBe(true)
    expect(b.store.owns()).toBe(true)
    act(() => {
      b.result.current.startTimer()
    })
    await settled()
    clock.t = T0 + 25 * MIN + 1000
    await everyTabLooks()
    expect(a.chime).toHaveBeenCalledTimes(1)
    expect(b.chime).toHaveBeenCalledTimes(1)
  })
})

describe('a write that fails', () => {
  it('keeps what the learner did, says it could not save, and saves everything (the lengths too) once storage takes it', async () => {
    const { clock, local, made } = tabs(1)
    const [a] = made as [Tab]
    act(() => {
      a.result.current.startTimer()
    })
    await settled()
    clock.t += MIN
    local.failWrites = true
    act(() => {
      a.result.current.pauseTimer()
      a.result.current.setLengths({ ...DEFAULT_LENGTHS, focus: 40 })
    })
    await settled()
    expect(a.result.current.status).toBe('paused')
    expect(a.result.current.lengths.focus).toBe(40)
    expect(a.result.current.persisted).toBe(false)
    // A look in between does not undo it.
    await everyTabLooks()
    expect(a.result.current.status).toBe('paused')
    local.failWrites = false
    clock.t += 6000
    await everyTabLooks()
    expect(a.result.current.persisted).toBe(true)
    expect(stored(local)?.lengths.focus).toBe(40)
    expect(stored(local)?.timer.endsAt).toBeNull()
    // A reload finds it all.
    const again = renderHook(() => useFocusTimer(createFocusStore(OWNER, tabEnv({ tab: 'again', clock, locks: null, local, session: fakeStorage() })), vi.fn()))
    expect(again.result.current.status).toBe('ready')
  })
})
