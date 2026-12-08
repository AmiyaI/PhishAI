// The focus sound's wiring: when it may sound, which tab may, and that the audio itself (the
// AudioContext, not only the player) sleeps whenever nothing should sound. The synthesiser is
// replaced by a recorder, so these tests are about decisions; its sound is measured in
// e2e/focus-sound.spec.ts, and its wiring in a real browser in e2e/focus-timer.spec.ts.
import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RETIRE_AFTER } from './fades.ts'
import { keepSoundSettingsOf } from '../reward/sound/soundStore.ts'
import { focusKeys } from './storage.ts'
import { useFocusSound } from './useFocusSound.ts'

const OWNER = 'sub-learner'
const keys = focusKeys(OWNER)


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
  const view = renderHook(({ on }) => useFocusSound(OWNER, on), { initialProps: { on: playing } })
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

describe('each tab’s sound is its own', () => {
  it('a tab with consent and a running phase sounds, with no question of another tab', async () => {
    const view = await soundOn()
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
    expect(view.result.current.on).toBe(true)
  })

  it('the kind and the volume are written alone, and a refused write is said and tried again with the next change', async () => {
    const view = await soundOn()
    act(() => {
      view.result.current.setKind('rain')
    })
    expect(window.localStorage.getItem(keys.kind)).toBe('rain')
    expect(window.localStorage.getItem(keys.volume)).toBeNull()
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    act(() => {
      view.result.current.setVolume(30)
    })
    expect(view.result.current.mixUnsaved).toBe(true)
    expect(view.result.current.mix.volume).toBe(30)
    set.mockRestore()
    act(() => {
      view.result.current.setVolume(35)
    })
    expect(view.result.current.mixUnsaved).toBe(false)
    expect(window.localStorage.getItem(keys.volume)).toBe('35')
  })

  it('keeps every refused choice until it is saved: a kind refused, writes back, a volume changed, and the kind is saved too', async () => {
    const view = await soundOn()
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    act(() => {
      view.result.current.setKind('rain')
    })
    expect(view.result.current.mixUnsaved).toBe(true)
    set.mockRestore()
    act(() => {
      view.result.current.setVolume(35)
    })
    expect(view.result.current.mixUnsaved).toBe(false)
    expect(window.localStorage.getItem(keys.kind)).toBe('rain')
    expect(window.localStorage.getItem(keys.volume)).toBe('35')
  })

  it('an Off that could not be saved stays Off in this page whatever storage says, is said plainly, and is saved when storage takes it', async () => {
    const view = await soundOn()
    expect(window.localStorage.getItem(keys.ambient)).toBe('on')
    const remove = vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    act(() => {
      view.result.current.setOn(false)
    })
    // Storage still says on; this page does not sound, shows Off and says so.
    expect(window.localStorage.getItem(keys.ambient)).toBe('on')
    expect(view.result.current.on).toBe(false)
    expect(view.result.current.unsavedOff).toBe(true)
    expect(players[0]?.stop).toHaveBeenCalled()
    const starts = players[0]?.start.mock.calls.length ?? 0
    await pass(10)
    expect(players[0]?.start.mock.calls.length).toBe(starts)
    remove.mockRestore()
    // Retried with the next change, or the next look.
    await pass(3)
    expect(window.localStorage.getItem(keys.ambient)).toBeNull()
    expect(view.result.current.unsavedOff).toBe(false)
    expect(view.result.current.on).toBe(false)
  })

  it('after the cleanup (signing out) no handler writes anything for the learner', async () => {
    const view = await soundOn()
    keepSoundSettingsOf(null)
    act(() => {
      view.result.current.setKind('rain')
      view.result.current.setVolume(10)
      view.result.current.setOn(true)
    })
    expect(window.localStorage.getItem(keys.kind)).toBeNull()
    expect(window.localStorage.getItem(keys.volume)).toBeNull()
    expect(window.localStorage.getItem(keys.ambient)).toBeNull()
  })
})

describe('no timer outlives the hook', () => {
  it('the audio’s sleep timer is cleared on unmount: nothing is left running', async () => {
    const view = await soundOn()
    // Not sounding any more: the audio is about to be put to sleep after its fade.
    view.rerender({ on: false })
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    view.unmount()
    expect(vi.getTimerCount()).toBe(0)
    await pass(5)
    expect(FakeContext.made[0]?.state).toBe('closed')
  })

  it('and by the sign out cleanup, which closes the hook while it is still mounted', async () => {
    const view = await soundOn()
    view.rerender({ on: false })
    const before = vi.getTimerCount()
    expect(before).toBeGreaterThan(0)
    keepSoundSettingsOf(null)
    const left = vi.getTimerCount()
    expect(left).toBeLessThan(before)
    view.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})
