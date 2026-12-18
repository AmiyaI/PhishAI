// Sound is on by default (the owner's decision of 2026-12-10): a learner who never chose hears the
// reward sounds, an explicit off is always honoured, and whenever the choice cannot be read or an
// off cannot be kept the result is silence. The synthesiser is replaced by a recorder, so these
// tests are about decisions; the sound itself is measured in e2e/reward-sound.spec.ts.
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useLayoutEffect } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { mockMatchMedia } from '../../test/media.ts'
import { LADDER, type Step } from '../ladder.ts'
import { HeaderSound } from './SoundControls.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { forgetStorageProbe, keepSoundSettingsOf, readStoredSetting, soundKeys, storeSetting, useFeedback, type Feedback } from './soundStore.ts'

const engine = { play: vi.fn(), stop: vi.fn() }
const loadEngine = () => Promise.resolve({ createEngine: () => engine, hapticOf: (step: Step) => LADDER[step].haptic } as unknown as typeof import('./engine.ts'))

const LEARNER = 'sub-learner'
const { sound: SOUND, vibration: VIBRATION } = soundKeys(LEARNER)

let made: { state: AudioContextState }[] = []
class FakeContext {
  state: AudioContextState = 'suspended'
  constructor() {
    made.push(this)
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

const probe: { feedback: Feedback | null } = { feedback: null }
function Probe() {
  const value = useFeedback()
  useLayoutEffect(() => {
    probe.feedback = value
  })
  return null
}

function renderSound(owner = LEARNER) {
  return render(
    <MotionProvider>
      <SoundProvider owner={owner} loadEngine={loadEngine}>
        <Probe />
        <HeaderSound />
      </SoundProvider>
    </MotionProvider>,
  )
}

/** A press anywhere, which lets the audio start, and the audio running. */
async function pressAndStart() {
  fireEvent.pointerDown(window)
  await waitFor(() => {
    expect(made[0]?.state).toBe('running')
  })
  await act(async () => {
    await Promise.resolve()
  })
}

beforeEach(() => {
  made = []
  probe.feedback = null
  engine.play.mockClear()
  engine.stop.mockClear()
  mockMatchMedia()
  vi.stubGlobal('AudioContext', FakeContext)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('reward sound defaults to on', () => {
  it('reads on for a learner who never chose, vibration stays off, and no audio exists before a press', async () => {
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    expect(probe.feedback?.vibration).toBe(false)
    expect(made).toHaveLength(0)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    await pressAndStart()
    act(() => {
      probe.feedback?.play('tick', 2)
    })
    expect(engine.play).toHaveBeenCalledWith('tick', 2, [])
  })

  it('keeps an explicit off: it reads off after a reload, nothing starts and nothing plays', () => {
    window.localStorage.setItem(SOUND, 'off')
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('writes the off, so the choice is a stored value and not an absence', async () => {
    renderSound()
    await pressAndStart()
    await userEvent.click(screen.getByRole('button', { name: 'Sound on, turn off' }))
    expect(window.localStorage.getItem(SOUND)).toBe('off')
    expect(probe.feedback?.sound).toBe(false)
    expect(screen.getByText('Sound off.')).toBeInTheDocument()
    expect(engine.stop).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Sound off, turn on' }))
    expect(window.localStorage.getItem(SOUND)).toBe('on')
    expect(screen.getByText('Sound on.')).toBeInTheDocument()
  })

  it('reads a value it does not know as off', () => {
    window.localStorage.setItem(SOUND, 'maybe')
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
  })
})

describe('silence when the choice cannot be kept or read', () => {
  it('is silent, and says why, when storage cannot be read', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.unsaved.sound).toBe(true)
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('is silent when nothing is stored and storage cannot be written: an off could not be kept, so the default is not taken as consent', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('holds an off that could not be saved: silent now, whatever storage says after', async () => {
    renderSound()
    await pressAndStart()
    // Writing works for the probe but the off itself is refused.
    const original: (this: Storage, key: string, value: string) => void = Reflect.get(Storage.prototype, 'setItem')
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key: string, value: string) {
      if (key === SOUND) throw new Error('refused')
      original.call(this, key, value)
    })
    await userEvent.click(screen.getByRole('button', { name: 'Sound on, turn off' }))
    expect(probe.feedback?.sound).toBe(false)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(made[0]?.state).toBe('suspended')
  })

  it('follows another tab that turned it off, even before its event arrives', async () => {
    renderSound()
    await pressAndStart()
    window.localStorage.setItem(SOUND, 'off')
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(probe.feedback?.sound).toBe(false)
  })

  it('goes silent when storage becomes unreadable after it was on', async () => {
    renderSound()
    await pressAndStart()
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('is not changed by reduced motion or the motion pause', async () => {
    mockMatchMedia({ '(prefers-reduced-motion: reduce)': true })
    renderSound()
    await pressAndStart()
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).toHaveBeenCalled()
  })
})

describe('per learner', () => {
  it('a learner who muted keeps it while signed in; another account signing in removes it and starts on the default', () => {
    window.localStorage.setItem(SOUND, 'off')
    window.localStorage.setItem(VIBRATION, 'on')
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    // Another account signs in (AuthProvider): this learner's entries go.
    keepSoundSettingsOf('another-learner')
    expect(window.localStorage.getItem(SOUND)).toBeNull()
    expect(window.localStorage.getItem(VIBRATION)).toBeNull()
    renderSound('another-learner')
    expect(probe.feedback?.sound).toBe(true)
    expect(probe.feedback?.vibration).toBe(false)
  })

  it('never carries a mute from one learner to another', () => {
    window.localStorage.setItem(soundKeys('first').sound, 'off')
    renderSound('second')
    expect(probe.feedback?.sound).toBe(true)
  })
})

describe('the master switch tells the focus sound and chime', () => {
  it('audible() is the stored consent at this moment', () => {
    renderSound()
    expect(probe.feedback?.audible()).toBe(true)
    window.localStorage.setItem(SOUND, 'off')
    expect(probe.feedback?.audible()).toBe(false)
  })
})

const FOCUS_AMBIENT = `phishai-sound:${LEARNER}:focus-ambient`
const OFFER = `phishai-sound:${LEARNER}:offer`
const MIGRATED = `phishai-sound:${LEARNER}:migrated`

describe('a learner of the build before sound was on by default keeps their off (review of #55, finding 1)', () => {
  it('reads sound and focus sound as off when the one time offer was made and nothing was turned on, writes the offs, and drops the dead offer entry', () => {
    window.localStorage.setItem(OFFER, 'made')
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(window.localStorage.getItem(SOUND)).toBe('off')
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
    expect(window.localStorage.getItem(OFFER)).toBeNull()
    expect(window.localStorage.getItem(MIGRATED)).not.toBeNull()
  })

  it('does the same for a learner whose only trace is a focus preference', () => {
    window.localStorage.setItem(`phishai-sound:${LEARNER}:focus-kind`, 'rain')
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
  })

  it('keeps a stored on as on, and still turns the focus sound off (its absence was its off)', () => {
    window.localStorage.setItem(SOUND, 'on')
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
  })

  it('gives a learner with no trace the default, and a focus preference they set later is not read as a trace', () => {
    const view = renderSound()
    expect(probe.feedback?.sound).toBe(true)
    expect(window.localStorage.getItem(SOUND)).toBeNull()
    expect(window.localStorage.getItem(MIGRATED)).not.toBeNull()
    view.unmount()
    window.localStorage.setItem(`phishai-sound:${LEARNER}:focus-kind`, 'pink')
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBeNull()
  })

  it('is idempotent: a second run changes nothing', () => {
    window.localStorage.setItem(OFFER, 'made')
    const view = renderSound()
    const after = JSON.stringify(Object.entries(window.localStorage).sort())
    view.unmount()
    renderSound()
    expect(JSON.stringify(Object.entries(window.localStorage).sort())).toBe(after)
  })

  it('is silent where the offs cannot be written', () => {
    window.localStorage.setItem(OFFER, 'made')
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })
})

describe('an explicit off survives a sign out (review of #55, finding 2)', () => {
  it('keeps the off of the sound and the focus sound, with the marker, and clears everything else', () => {
    window.localStorage.setItem(OFFER, 'made')
    renderSound()
    window.localStorage.setItem(VIBRATION, 'on')
    window.localStorage.setItem(`phishai-sound:${LEARNER}:focus-kind`, 'rain')
    window.sessionStorage.setItem(`phishai-sound:${LEARNER}:focus-timer`, '{}')
    keepSoundSettingsOf(null)
    expect(Object.keys(window.localStorage).sort()).toEqual([FOCUS_AMBIENT, MIGRATED, SOUND].sort())
    expect(Object.keys(window.sessionStorage)).toEqual([])
  })

  it('does not keep an on, and removes the marker of a learner with no off', () => {
    renderSound()
    window.localStorage.setItem(SOUND, 'on')
    keepSoundSettingsOf(null)
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-sound:'))).toEqual([])
  })

  it('has the same learner signing in again still off, without re-reading it as a legacy trace', () => {
    window.localStorage.setItem(SOUND, 'off')
    renderSound().unmount()
    keepSoundSettingsOf(null)
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    // Its focus sound was off in the old build too (absent), and stays so.
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
  })

  it('keeps a mute of sound alone from turning a focus sound the learner never touched off', () => {
    const view = renderSound()
    act(() => {
      probe.feedback?.setSound(false)
    })
    view.unmount()
    keepSoundSettingsOf(null)
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBeNull()
  })

  it('removes it when another account signs in', () => {
    window.localStorage.setItem(SOUND, 'off')
    renderSound().unmount()
    keepSoundSettingsOf(null)
    keepSoundSettingsOf('another-learner')
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-sound:'))).toEqual([])
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
  })
})

describe('storage probing and an off that could not be saved (review of #55, findings 4 and 6)', () => {
  it('probes by writing once per page, not on every read, and again after a write failed', () => {
    const set = vi.spyOn(Storage.prototype, 'setItem')
    renderSound()
    const probes = () => set.mock.calls.filter(([key]) => key === 'phishai-sound:device:probe').length
    expect(probes()).toBe(1)
    for (let at = 0; at < 5; at++) {
      act(() => {
        probe.feedback?.audible()
      })
    }
    expect(probes()).toBe(1)
    // A write that fails is noticed, so the next read of the default asks again.
    set.mockImplementationOnce(() => {
      throw new Error('full')
    })
    storeSetting(VIBRATION, true)
    act(() => {
      window.localStorage.removeItem(SOUND)
      probe.feedback?.audible()
    })
    expect(probes()).toBe(2)
  })

  it('reads the default as unknown (silence) when the probe key could not be removed again', () => {
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(readStoredSetting(SOUND, true)).toBeNull()
  })

  it('holds an off that could not be saved over an earlier stored on, across a reload, until a save works', () => {
    window.localStorage.setItem(SOUND, 'on')
    const original: (this: Storage, key: string, value: string) => void = Reflect.get(Storage.prototype, 'setItem')
    const set = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key: string, value: string) {
      if (key === SOUND) throw new Error('refused')
      original.call(this, key, value)
    })
    expect(storeSetting(SOUND, false)).toBe(false)
    // Storage still says on, but this tab's record of the off wins, in a new page of the tab too.
    expect(window.localStorage.getItem(SOUND)).toBe('on')
    forgetStorageProbe()
    expect(readStoredSetting(SOUND, true)).toBe(false)
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    set.mockRestore()
    expect(storeSetting(SOUND, true)).toBe(true)
    expect(readStoredSetting(SOUND, true)).toBe(true)
  })

  it('stays silent and says so when nothing can be written at all', async () => {
    window.localStorage.setItem(SOUND, 'on')
    renderSound()
    await pressAndStart()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    await userEvent.click(screen.getByRole('button', { name: 'Sound on, turn off' }))
    expect(probe.feedback?.sound).toBe(false)
    expect(screen.getByText(/could not save the sound setting/)).toBeInTheDocument()
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
  })
})

describe('a stale page creates no audio (review of #55, finding 5)', () => {
  it('makes no AudioContext on a press when its off has not reached it yet', () => {
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    window.localStorage.setItem(SOUND, 'off')
    fireEvent.pointerDown(window)
    fireEvent.click(window)
    expect(made).toHaveLength(0)
  })
})

describe('a sign out in another tab never writes an entry or flips a chosen on (second review of #55, item 1)', () => {
  it('leaves a chosen sound on alone: the other tab’s cleanup removes the entry, this tab writes nothing and still has sound on', () => {
    window.localStorage.setItem(SOUND, 'on')
    window.localStorage.setItem(FOCUS_AMBIENT, 'off')
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    // Tab B signs out: its cleanup keeps the focus sound's off and the marker, and removes the sound's on.
    keepSoundSettingsOf(null)
    const before = JSON.stringify(Object.entries(window.localStorage).sort())
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND, oldValue: 'on', newValue: null, storageArea: window.localStorage }))
    })
    expect(JSON.stringify(Object.entries(window.localStorage).sort())).toBe(before)
    expect(window.localStorage.getItem(SOUND)).toBeNull()
    // Still on in this page: a removal is only a removal. (The focus sound's own mirror is in useFocusSound.test.tsx.)
    expect(probe.feedback?.sound).toBe(true)
  })
})

describe('the migration is done only when every off it needed was saved (second review of #55, item 2)', () => {
  /** Refuses the writes of the named keys only, and lets everything else through. */
  function refuse(...names: string[]) {
    const original: (this: Storage, key: string, value: string) => void = Reflect.get(Storage.prototype, 'setItem')
    return vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key: string, value: string) {
      if (names.includes(key)) throw new Error('refused')
      original.call(this, key, value)
    })
  }

  it('writes no marker when the sound’s off could not be saved while the others were, stays silent for it, and finishes on the next mount', () => {
    window.localStorage.setItem(OFFER, 'made')
    const spy = refuse(SOUND)
    const view = renderSound()
    expect(window.localStorage.getItem(MIGRATED)).toBeNull()
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
    expect(probe.feedback?.sound).toBe(false)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    view.unmount()
    spy.mockRestore()
    renderSound()
    expect(window.localStorage.getItem(SOUND)).toBe('off')
    expect(window.localStorage.getItem(MIGRATED)).not.toBeNull()
    expect(window.localStorage.getItem(OFFER)).toBeNull()
    expect(probe.feedback?.sound).toBe(false)
  })

  it('and the other way round: the focus sound’s off refused, the sound’s saved, no marker, retried', () => {
    window.localStorage.setItem(OFFER, 'made')
    const spy = refuse(FOCUS_AMBIENT)
    const view = renderSound()
    expect(window.localStorage.getItem(SOUND)).toBe('off')
    expect(window.localStorage.getItem(MIGRATED)).toBeNull()
    view.unmount()
    spy.mockRestore()
    renderSound()
    expect(window.localStorage.getItem(FOCUS_AMBIENT)).toBe('off')
    expect(window.localStorage.getItem(MIGRATED)).not.toBeNull()
  })

  it('keeps the offer entry until the migration is done', () => {
    window.localStorage.setItem(OFFER, 'made')
    refuse(SOUND)
    renderSound()
    expect(window.localStorage.getItem(OFFER)).toBe('made')
  })
})

describe('the limit of storage that cannot be written at all (second review of #55, item 4)', () => {
  it('holds a mute only while the page lives when an earlier on is stored and nothing can be written: a reload hears sound again, and the line says the choice could not be saved', async () => {
    window.localStorage.setItem(SOUND, 'on')
    window.localStorage.setItem(MIGRATED, '1')
    const view = renderSound()
    await pressAndStart()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    await userEvent.click(screen.getByRole('button', { name: 'Sound on, turn off' }))
    // Muted while this page lives, and told plainly that it was not saved.
    expect(probe.feedback?.sound).toBe(false)
    expect(screen.getByText(/could not save the sound setting/)).toBeInTheDocument()
    view.unmount()
    // A reload empties what the page held in memory.
    forgetStorageProbe()
    // The stored on is all there is to read. A known limit, not a promise: nothing could be written to say otherwise.
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
  })
})

describe('what sign out prunes of an unsaved off (third review of #55, item 3)', () => {
  /** Refuses the writes of one key only. */
  function refuse(name: string) {
    const original: (this: Storage, key: string, value: string) => void = Reflect.get(Storage.prototype, 'setItem')
    return vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key: string, value: string) {
      if (key === name) throw new Error('refused')
      original.call(this, key, value)
    })
  }

  it('holds the unsaved off while the same learner stays signed in, whatever else is cleaned', () => {
    const spy = refuse(SOUND)
    expect(storeSetting(SOUND, false)).toBe(false)
    spy.mockRestore()
    keepSoundSettingsOf(LEARNER)
    expect(readStoredSetting(SOUND, true)).toBe(false)
    expect(window.sessionStorage.getItem(`${SOUND}:held-off`)).toBe('1')
  })

  it('drops the page’s hold and the tab’s record at sign out, as the privacy text says', () => {
    const spy = refuse(SOUND)
    storeSetting(SOUND, false)
    spy.mockRestore()
    keepSoundSettingsOf(null)
    expect(window.sessionStorage.getItem(`${SOUND}:held-off`)).toBeNull()
    expect(readStoredSetting(SOUND, true)).toBe(true)
  })

  it('drops it when another account signs in, and never touches the signed in learner’s own', () => {
    const spy = refuse(SOUND)
    storeSetting(SOUND, false)
    spy.mockRestore()
    keepSoundSettingsOf('another-learner')
    expect(readStoredSetting(SOUND, true)).toBe(true)
    const mine = soundKeys('another-learner').sound
    const own = refuse(mine)
    storeSetting(mine, false)
    own.mockRestore()
    keepSoundSettingsOf('another-learner')
    expect(readStoredSetting(mine, true)).toBe(false)
  })
})
