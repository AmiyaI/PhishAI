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
  /** How many times resume() was asked for, to see it asked inside the press. */
  static resumed = 0
  state: AudioContextState = 'suspended'
  constructor() {
    FakeContext.made.push(this)
  }
  resume() {
    FakeContext.resumed += 1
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
  master.on = true
  FakeContext.made = []
  FakeContext.resumed = 0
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

/** The master Sound setting (the header's speaker), as the page would hand it over. */
const master = { on: true, audible: () => master.on }

function mount(playing: boolean) {
  const view = renderHook(({ on, heard: masterOn }) => useFocusSound(OWNER, on, { on: masterOn, audible: master.audible }), { initialProps: { on: playing, heard: master.on } })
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

describe('the focus sound is on by default, and a learner can turn it off', () => {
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
    expect(players.flatMap((player) => player.start.mock.calls)).toEqual([])
  })
})

describe('the audio sleeps whenever nothing should sound', () => {
  it('on pause or a break: the bed fades out, then the context is suspended, not left running', async () => {
    const view = await soundOn()
    expect(FakeContext.made[0]?.state).toBe('running')
    view.rerender({ on: false, heard: master.on })
    expect(players[0]?.stop).toHaveBeenCalled()
    // Still fading: the audio is not cut under it.
    await pass(RETIRE_AFTER / 2)
    expect(FakeContext.made[0]?.state).toBe('running')
    await pass(RETIRE_AFTER)
    expect(FakeContext.made[0]?.state).toBe('suspended')
  })

  it('wakes again with the next press, and sounds when a focus phase runs', async () => {
    const view = await soundOn()
    view.rerender({ on: false, heard: master.on })
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
    view.rerender({ on: true, heard: master.on })
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(1)
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start).toHaveBeenCalledTimes(2)
  })

  it('when consent is removed mid play (another tab, signing out): stops, and the context sleeps', async () => {
    await soundOn()
    window.localStorage.setItem(keys.ambient, 'off')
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
    const remove = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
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
    expect(window.localStorage.getItem(keys.ambient)).toBe('off')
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
    view.rerender({ on: false, heard: master.on })
    expect(vi.getTimerCount()).toBeGreaterThan(0)
    view.unmount()
    expect(vi.getTimerCount()).toBe(0)
    await pass(5)
    expect(FakeContext.made[0]?.state).toBe('closed')
  })

  it('and by the sign out cleanup, which closes the hook while it is still mounted', async () => {
    const view = await soundOn()
    view.rerender({ on: false, heard: master.on })
    const before = vi.getTimerCount()
    expect(before).toBeGreaterThan(0)
    keepSoundSettingsOf(null)
    const left = vi.getTimerCount()
    expect(left).toBeLessThan(before)
    view.unmount()
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('the focus sound is on by default and under the master Sound setting (the owner’s decision of 2026-12-10)', () => {
  it('sounds for a learner who never chose: a press wakes the audio, and a running focus phase plays the bed', async () => {
    const view = mount(true)
    expect(view.result.current.on).toBe(true)
    expect(FakeContext.made).toHaveLength(0)
    press()
    await settled()
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
  })

  it('keeps an explicit off of its own: silent, whatever the master says', async () => {
    window.localStorage.setItem(keys.ambient, 'off')
    const view = mount(true)
    expect(view.result.current.on).toBe(false)
    press()
    await settled()
    expect(players.flatMap((player) => player.start.mock.calls)).toEqual([])
  })

  it('is silent while the master is off, though its own switch is on, and says it is muted', async () => {
    master.on = false
    const view = mount(true)
    expect(view.result.current.on).toBe(true)
    expect(view.result.current.muted).toBe(true)
    press()
    await settled()
    expect(players.flatMap((player) => player.start.mock.calls)).toEqual([])
  })

  it('stops, and the audio sleeps, when the master is turned off mid play; plays again when it is back on', async () => {
    const view = mount(true)
    press()
    await settled()
    expect(players[0]?.start).toHaveBeenCalled()
    master.on = false
    view.rerender({ on: true, heard: false })
    expect(players[0]?.stop).toHaveBeenCalled()
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
    master.on = true
    view.rerender({ on: true, heard: true })
    press()
    await settled()
    expect(FakeContext.made[0]?.state).toBe('running')
    expect(players[0]?.start.mock.calls.length).toBeGreaterThan(1)
  })

  it('reads the master at the moment of output: an off its page has not been told of yet still silences it', async () => {
    const view = mount(true)
    press()
    await settled()
    // The page was not re-rendered (no event yet), but the master's stored value says off.
    master.on = false
    const before = players[0]?.start.mock.calls.length ?? 0
    await pass(3)
    expect(players[0]?.stop).toHaveBeenCalled()
    expect(players[0]?.start.mock.calls.length).toBe(before)
    view.unmount()
  })

  it('is silent when nothing is stored and the browser would not keep an off', async () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    mount(true)
    press()
    await settled()
    expect(players.flatMap((player) => player.start.mock.calls)).toEqual([])
  })

  it('makes no AudioContext on a press when the master’s off, or its own, has not reached the page yet (review of #55)', async () => {
    mount(true)
    master.on = false
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(0)
    master.on = true
    window.localStorage.setItem(keys.ambient, 'off')
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(0)
  })
})

describe('the focus sound makes its audio only when it is about to play (CI of #55)', () => {
  it('makes no AudioContext on any press while no focus phase runs', async () => {
    mount(false)
    press()
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(0)
  })

  it('makes none when its own switch is turned on with no phase running', async () => {
    const view = mount(false)
    act(() => {
      view.result.current.setOn(true)
    })
    await settled()
    expect(FakeContext.made).toHaveLength(0)
  })

  it('makes it inside the press that starts a phase: prime() in that press, then the bed starts when the phase runs', async () => {
    const view = mount(false)
    // Start or Resume, a press: it primes before the phase is running.
    act(() => {
      view.result.current.prime()
    })
    // Made and resumed in the press itself, with no await before either (Safari wants the call inside the gesture).
    expect(FakeContext.made).toHaveLength(1)
    expect(FakeContext.resumed).toBe(1)
    await settled()
    expect(FakeContext.made[0]?.state).toBe('running')
    view.rerender({ on: true, heard: master.on })
    await settled()
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
  })

  it('primes nothing when its own switch is off, or the master is off', async () => {
    window.localStorage.setItem(keys.ambient, 'off')
    const own = mount(false)
    act(() => {
      own.result.current.prime()
    })
    own.unmount()
    window.localStorage.setItem(keys.ambient, 'on')
    master.on = false
    const muted = mount(false)
    act(() => {
      muted.result.current.prime()
    })
    await settled()
    expect(FakeContext.made).toHaveLength(0)
  })

  it('does not leave the audio running when the press that primed it started no phase', async () => {
    const view = mount(false)
    act(() => {
      view.result.current.prime()
    })
    await settled()
    await pass(RETIRE_AFTER + 1)
    expect(FakeContext.made[0]?.state).toBe('suspended')
    expect(players.flatMap((player) => player.start.mock.calls)).toEqual([])
  })
})

describe('a focus phase restored by a reload (third review of #55)', () => {
  it('runs silent, with no audio made, until the learner’s next press; then the press makes it and the bed plays', async () => {
    const view = mount(true)
    await pass(5)
    expect(FakeContext.made).toHaveLength(0)
    expect(players).toHaveLength(0)
    expect(view.result.current.waiting).toBe(true)
    press()
    await settled()
    expect(FakeContext.made).toHaveLength(1)
    expect(FakeContext.resumed).toBe(1)
    expect(players[0]?.start).toHaveBeenLastCalledWith('brown', 60)
    expect(view.result.current.waiting).toBe(false)
  })

  it('is not waiting for a press when the sound is off, muted, or no focus phase runs', () => {
    expect(mount(false).result.current.waiting).toBe(false)
    master.on = false
    expect(mount(true).result.current.waiting).toBe(false)
  })

  it('is not shown as waiting in the press that starts a phase: prime has the audio on its way', async () => {
    const view = mount(false)
    act(() => {
      view.result.current.prime()
    })
    view.rerender({ on: true, heard: master.on })
    expect(view.result.current.waiting).toBe(false)
    await settled()
    expect(view.result.current.waiting).toBe(false)
  })
})

describe('a sign out cleanup in another tab (third review of #55)', () => {
  it('leaves a focus sound the learner left on alone, and writes nothing: the removal is only a removal', async () => {
    window.localStorage.setItem(`phishai-sound:${OWNER}:sound`, 'off')
    window.localStorage.setItem(`phishai-sound:${OWNER}:migrated`, '1')
    window.localStorage.setItem(keys.ambient, 'on')
    const view = mount(true)
    press()
    await settled()
    // The other tab signs out: its cleanup keeps the sound's off and the marker, and removes the focus sound's on.
    keepSoundSettingsOf(null)
    const before = JSON.stringify(Object.entries(window.localStorage).sort())
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: keys.ambient, oldValue: 'on', newValue: null, storageArea: window.localStorage }))
    })
    expect(JSON.stringify(Object.entries(window.localStorage).sort())).toBe(before)
    // Nothing was written, and the hook did not decide it was turned off.
    expect(window.localStorage.getItem(keys.ambient)).toBeNull()
    expect(view.result.current.on).toBe(true)
  })
})

