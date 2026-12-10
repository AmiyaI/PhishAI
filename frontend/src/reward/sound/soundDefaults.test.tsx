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
import { keepSoundSettingsOf, soundKeys, useFeedback, type Feedback } from './soundStore.ts'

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
    const original = Storage.prototype.setItem.bind(window.localStorage)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
      if (key === SOUND) throw new Error('refused')
      original(key, value)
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
