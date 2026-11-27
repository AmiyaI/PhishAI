// The focus sound's wiring: when it may sound, which tab may, and that the audio itself (the
// AudioContext, not only the player) sleeps whenever nothing should sound. The synthesiser is
// replaced by a recorder, so these tests are about decisions; its sound is measured in
// e2e/focus-sound.spec.ts, and its wiring in a real browser in e2e/focus-timer.spec.ts.
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RETIRE_AFTER } from './fades.ts'
import { FakeLocks, fakeStorage, tabEnv, type Clock } from '../test/focusEnv.ts'
import { ownerShared } from './shared.ts'
import { focusKeys } from './storage.ts'
import { createFocusStore } from './store.ts'
import { useFocusSound } from './useFocusSound.ts'

const OWNER = 'sub-learner'
const keys = focusKeys(OWNER)

/** One learner's tabs: the first is the one under test; `other` is a second tab of the same account. */
const clock: Clock = { t: 1_800_000_000_000 }
let locks: FakeLocks
let local: ReturnType<typeof fakeStorage>
function storeFor(tab: string) {
  return createFocusStore(OWNER, tabEnv({ tab, clock, locks, local }))
}
let store = storeFor('this-tab')

const players = vi.hoisted(() => [] as { start: ReturnType<typeof vi.fn>; setVolume: ReturnType<typeof vi.fn>; stop: ReturnType<typeof vi.fn>; dispose: ReturnType<typeof vi.fn> }[])
vi.mock('./ambient.ts', () => ({
  createPlayer: () => {
    const player = { start: vi.fn(), setVolume: vi.fn(), stop: vi.fn(), dispose: vi.fn(), playing: () => true }
    players.push(player)
    return player
  },
}))

class FakeContext {
  static made: FakeContext[] = []
  state: AudioContextState = 'suspended'
  constructor() {
    FakeContext.made.push(this)
  }
  resume() {
    this.state = 'running'
    return Promise.resolve()
  }
  suspend() {
    this.state = 'suspended'
    return Promise.resolve()
  }
  close() {
    this.state = 'closed'
    return Promise.resolve()
  }
}

beforeEach(() => {
  locks = new FakeLocks()
  local = fakeStorage()
  store = storeFor('this-tab')
  FakeContext.made = []
  players.length = 0
  vi.stubGlobal('AudioContext', FakeContext)
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] })
})
afterEach(() => {
  vi.useRealTimers()
})

async function settled() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}
async function pass(seconds: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(seconds * 1000)
  })
}
function press() {
  act(() => {
    window.dispatchEvent(new Event('pointerdown'))
  })
}
function heard(key: string) {
  act(() => {
    window.dispatchEvent(new StorageEvent('storage', { key }))
  })
}

function mount(playing: boolean) {
  const view = renderHook(({ on }) => useFocusSound(OWNER, store, on), { initialProps: { on: playing } })
  return view
}

/** Turns the sound on in a press, with a focus phase running, and lets the audio start. */
async function soundOn(playing = true) {
  const view = mount(playing)
  act(() => {
    view.result.current.setOn(true)
  })
  await settled()
  return view
}

describe('the focus sound is off until the learner turns it on', () => {
  it('makes no audio before a press, whatever else runs', async () => {
    mount(true)
    await pass(5)
    expect(FakeContext.made).toHaveLength(0)
    expect(players).toHaveLength(0)
  })

  it('turns on in the press: one context, running, and the bed starts at the chosen kind and volume', async () => {
    await soundOn()
    expect(FakeContext.made).toHaveLength(1)
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
  })

  it('does not sound when the phase is not a running focus phase', async () => {
    await soundOn(false)
    expect(players[0]?.start).not.toHaveBeenCalled()
  })
})

describe('the audio sleeps whenever nothing should sound', () => {
  it('on pause or a break: the bed fades out, then the context is suspended, not left running', async () => {
    const view = await soundOn()
    expect(FakeContext.made[0]?.state).toBe('running')
    view.rerender({ on: false })
    expect(players[0]?.stop).toHaveBeenCalled()
    // Still fading: the audio is not cut under it.
    await pass(RETIRE_AFTER / 2)
    expect(FakeContext.made[0]?.state).toBe('running')
    await pass(RETIRE_AFTER)
    expect(FakeContext.made[0]?.state).toBe('suspended')
  })

  it('wakes again with the next press, and sounds when a focus phase runs', async () => {
    const view = await soundOn()
    view.rerender({ on: false })
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
    view.rerender({ on: true })
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(1)
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start).toHaveBeenCalledTimes(2)
  })

  it('when consent is removed mid play (another tab, signing out): stops, and the context sleeps', async () => {
    await soundOn()
    window.localStorage.removeItem(keys.ambient)
    heard(keys.ambient)
    expect(players[0]?.stop).toHaveBeenCalled()
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
  })

  it('consent that cannot be read is no sound: it fails closed', async () => {
    await soundOn()
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    await pass(3)
    expect(players[0]?.stop).toHaveBeenCalled()
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
  })

  it('leaving the app closes the audio and silences the player', async () => {
    const view = await soundOn()
    view.unmount()
    expect(players[0]?.dispose).toHaveBeenCalled()
    expect(FakeContext.made[0]?.state).toBe('closed')
  })
})

describe('only one tab sounds', () => {
  /** The learner presses in another tab of the same account: it takes the sound inside the lock, and this tab hears of it. */
  async function otherTabTakesIt() {
    await act(async () => {
      await storeFor('another-tab').transact((state) => ({ state: ownerShared(state, 'another-tab') }))
    })
    heard(keys.state)
  }

  it('the tab last pressed in: another taking over silences this one, which says so, and a press here takes it back', async () => {
    const view = await soundOn()
    expect(store.owns()).toBe(true)
    expect(view.result.current.owned).toBe(true)
    await otherTabTakesIt()
    expect(store.owns()).toBe(false)
    expect(view.result.current.owned).toBe(false)
    expect(players[0]?.stop).toHaveBeenCalled()
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
    const starts = players[0]?.start.mock.calls.length ?? 0
    // Not a single start while it is not the owner, however long it runs.
    await pass(10)
    expect(players[0]?.start.mock.calls.length).toBe(starts)
    // Pressed in here again: this tab sounds.
    press()
    await settled()
    await pass(0.1)
    expect(store.owns()).toBe(true)
    expect(view.result.current.owned).toBe(true)
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start.mock.calls.length ?? 0).toBeGreaterThan(starts)
  })

  it('a tab that was never pressed in does not sound, though it has consent and a running phase', async () => {
    window.localStorage.setItem(keys.ambient, 'on')
    await act(async () => {
      await storeFor('another-tab').transact((state) => ({ state: ownerShared(state, 'another-tab') }))
    })
    const view = mount(true)
    await pass(5)
    expect(players.every((player) => player.start.mock.calls.length === 0)).toBe(true)
    expect(FakeContext.made).toHaveLength(0)
    expect(view.result.current.owned).toBe(false)
  })

  it('where the timer is the tab’s own (no Web Locks) the sound is always this tab’s', async () => {
    store = createFocusStore(OWNER, tabEnv({ tab: 'solo', clock, locks: null, local, session: fakeStorage() }))
    const view = await soundOn()
    expect(view.result.current.owned).toBe(true)
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
  })
})
