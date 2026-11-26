import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useLayoutEffect } from 'react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { LADDER, type Step } from '../ladder.ts'
import { SoundToggle } from './SoundControls.tsx'
import { SoundAndMotion, VIBRATION_SUPPORT } from './SoundSettings.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { OFFER_STORAGE_KEY, SOUND_STORAGE_KEY, useFeedback, VIBRATION_STORAGE_KEY, type Feedback } from './soundStore.ts'
import { MotionProvider } from '../../motion/MotionProvider.tsx'

const engine = vi.hoisted(() => ({ play: vi.fn(), stop: vi.fn() }))
vi.mock('./engine.ts', () => ({
  createEngine: () => engine,
  hapticOf: (step: Step) => LADDER[step].haptic,
}))

/** Every AudioContext the page made. */
let made: FakeContext[] = []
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

/** What the page's provider holds, as the last render saw it. */
const probe: { feedback: Feedback | null } = { feedback: null }
/** The round bar's speaker (the footer's group has a Sound switch too, for the same setting). */
const speaker = () => screen.getAllByRole('switch', { name: 'Sound' })[0] ?? document.body
function Probe() {
  const value = useFeedback()
  useLayoutEffect(() => {
    probe.feedback = value
  })
  return null
}

function renderSound() {
  return render(
    <MotionProvider>
      <SoundProvider>
        <Probe />
        <SoundToggle />
        <SoundAndMotion action="" />
      </SoundProvider>
    </MotionProvider>,
  )
}

function activation(isActive: boolean, hasBeenActive = isActive) {
  Object.defineProperty(navigator, 'userActivation', { configurable: true, value: { isActive, hasBeenActive } })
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
  Reflect.deleteProperty(navigator, 'userActivation')
  Reflect.deleteProperty(navigator, 'vibrate')
  Reflect.deleteProperty(navigator, 'audioSession')
  vi.restoreAllMocks()
})

describe('sound and vibration', () => {
  it('are off by default, and nothing plays then', () => {
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.vibration).toBe(false)
    expect(speaker()).not.toBeChecked()
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('make no audio context before a press, even with sound on from an earlier visit; the next press makes it', async () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    expect(made).toHaveLength(0)
    // Nothing to play on yet: the moment is silent rather than late.
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(1)
    await waitFor(() => {
      expect(made[0]?.state).toBe('running')
    })
    await act(async () => {
      await Promise.resolve()
    })
    act(() => {
      probe.feedback?.play('tick', 2)
    })
    expect(engine.play).toHaveBeenCalledWith('tick', 2)
  })

  it('turn on with one press of the speaker, which starts the audio there, plays a tick, remembers it and says so', async () => {
    renderSound()
    await userEvent.click(speaker())
    expect(made).toHaveLength(1)
    await waitFor(() => {
      expect(engine.play).toHaveBeenCalledWith('tick', 0)
    })
    expect(screen.getAllByRole('switch', { name: 'Sound' }).every((toggle) => toggle.getAttribute('aria-checked') === 'true')).toBe(true)
    expect(window.localStorage.getItem(SOUND_STORAGE_KEY)).toBe('on')
    expect(screen.getByText('Sound on.')).toBeInTheDocument()
    await userEvent.click(speaker())
    expect(window.localStorage.getItem(SOUND_STORAGE_KEY)).toBeNull()
    expect(screen.getByText('Sound off.')).toBeInTheDocument()
    expect(engine.stop).toHaveBeenCalled()
  })

  it('start on a tap: a touch’s pointerdown grants no activation, its pointerup does', async () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    activation(false, true)
    renderSound()
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
    activation(true)
    fireEvent.pointerUp(window)
    expect(made).toHaveLength(1)
    await waitFor(() => {
      expect(made[0]?.state).toBe('running')
    })
  })

  it('suspend the audio when turned off, here or in another tab, and stop what plays', async () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    fireEvent.pointerUp(window)
    await waitFor(() => {
      expect(made[0]?.state).toBe('running')
    })
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(false)
    expect(engine.stop).toHaveBeenCalled()
    expect(made[0]?.state).toBe('suspended')
  })

  it('never start the audio outside a press, whatever calls for it', () => {
    activation(false, true)
    renderSound()
    act(() => {
      probe.feedback?.setSound(true)
    })
    fireEvent.pointerDown(window)
    expect(made).toHaveLength(0)
  })

  it('work without storage: the choice holds for the visit', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    await userEvent.click(speaker())
    expect(probe.feedback?.sound).toBe(true)
    act(() => {
      probe.feedback?.claimOffer('answer:a')
    })
    expect(probe.feedback?.offerFor).toBe('answer:a')
  })

  it('follow a change made in another tab', () => {
    renderSound()
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(true)
  })

  it('offer sound once, ever, on this device: to the first event that claims it, and to none after', () => {
    const view = renderSound()
    act(() => {
      probe.feedback?.claimOffer('answer:first')
      probe.feedback?.claimOffer('answer:second')
    })
    expect(probe.feedback?.offerFor).toBe('answer:first')
    expect(window.localStorage.getItem(OFFER_STORAGE_KEY)).toBe('made')
    view.unmount()
    renderSound()
    act(() => {
      probe.feedback?.claimOffer('answer:third')
    })
    expect(probe.feedback?.offerFor).toBeNull()
  })

  it('never change the device’s audio session, so a muted phone stays silent', async () => {
    const session = { type: 'auto' }
    Object.defineProperty(navigator, 'audioSession', { configurable: true, value: session })
    renderSound()
    await userEvent.click(speaker())
    await waitFor(() => {
      expect(engine.play).toHaveBeenCalled()
    })
    expect(session.type).toBe('auto')
  })

  it('keep their own setting: the motion pause and reduced motion do not turn sound on or off', async () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    await userEvent.click(screen.getByRole('button', { name: 'Pause animations' }))
    expect(probe.feedback?.sound).toBe(true)
    expect(speaker()).toBeChecked()
  })
})

describe('vibration', () => {
  it('is not offered where the device cannot vibrate, and the settings say where it works', () => {
    renderSound()
    expect(probe.feedback?.canVibrate).toBe(false)
    expect(screen.queryByRole('switch', { name: 'Vibration' })).toBeNull()
    expect(screen.getByText(VIBRATION_SUPPORT)).toBeInTheDocument()
  })

  it('is its own setting, off by default, and vibrates the step’s pattern only after a press', async () => {
    const vibrate = vi.fn(() => true)
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    mockMatchMedia({ '(pointer: coarse)': true })
    activation(false, false)
    window.localStorage.setItem(VIBRATION_STORAGE_KEY, 'on')
    renderSound()
    const toggle = screen.getByRole('switch', { name: 'Vibration' })
    expect(toggle).toBeChecked()
    await act(async () => {
      await Promise.resolve()
    })
    // Never before the page was pressed.
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(vibrate).not.toHaveBeenCalled()
    activation(true)
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(vibrate).toHaveBeenCalledWith([15, 40, 15])
    // A miss has none; a skipped moment stops it.
    vibrate.mockClear()
    act(() => {
      probe.feedback?.play('steady', 0)
      probe.feedback?.stop()
    })
    expect(vibrate).toHaveBeenCalledTimes(1)
    expect(vibrate).toHaveBeenCalledWith(0)
    // Sound stays off: vibration is its own setting.
    expect(probe.feedback?.sound).toBe(false)
  })
})
