import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useLayoutEffect } from 'react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { LADDER, type Step } from '../ladder.ts'
import { SoundToggle } from './SoundControls.tsx'
import { SoundAndMotion, VIBRATION_SUPPORT } from './SoundSettings.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { keepSoundSettingsOf, soundKeys, unsavedLine, useFeedback, type Feedback } from './soundStore.ts'
import { MotionProvider } from '../../motion/MotionProvider.tsx'

const engine = { play: vi.fn(), stop: vi.fn() }
/** How the synthesiser's download goes: at once (the default), held until released, or failing. */
const fetching = { gate: null as Promise<void> | null, fail: 0 }
const loadEngine = async () => {
  if (fetching.gate) await fetching.gate
  if (fetching.fail > 0) {
    fetching.fail -= 1
    throw new TypeError('Failed to fetch dynamically imported module')
  }
  return { createEngine: () => engine, hapticOf: (step: Step) => LADDER[step].haptic } as unknown as typeof import('./engine.ts')
}

const LEARNER = 'sub-learner'
const { sound: SOUND_STORAGE_KEY, vibration: VIBRATION_STORAGE_KEY, offer: OFFER_STORAGE_KEY } = soundKeys(LEARNER)

/** Every AudioContext the page made. */
let made: FakeContext[] = []
/** When set, a resume waits for it (the audio starting late, as on a slow phone). */
let resumeGate: Promise<void> | null = null
class FakeContext {
  state: AudioContextState = 'suspended'
  constructor() {
    made.push(this)
  }
  async resume() {
    if (resumeGate) await resumeGate
    if (this.state !== 'closed') this.state = 'running'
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

function renderSound(owner = LEARNER) {
  return render(
    <MotionProvider>
      <SoundProvider owner={owner} loadEngine={loadEngine}>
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

function deferred() {
  let release: () => void = () => undefined
  const promise = new Promise<void>((resolve) => {
    release = resolve
  })
  return { promise, release }
}

/** Lets pending promises (a download, a resume) run. */
async function settle() {
  await act(async () => {
    for (let turn = 0; turn < 6; turn++) await Promise.resolve()
  })
}

beforeEach(() => {
  fetching.gate = null
  fetching.fail = 0
  resumeGate = null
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
    expect(engine.play).toHaveBeenCalledWith('tick', 2, [])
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

  it('stay off without storage, and say plainly that the choice could not be saved (Codex’s third pass on #32)', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    renderSound()
    expect(probe.feedback?.sound).toBe(false)
    // The offer still works: it is shown, and answering it counts.
    act(() => {
      probe.feedback?.claimOffer('answer:a')
    })
    expect(probe.feedback?.offerFor).toBe('answer:a')
    await userEvent.click(speaker())
    await settle()
    // Consent that cannot be kept is no consent: off, the switch says so, and so do words beside it.
    expect(probe.feedback?.sound).toBe(false)
    expect(speaker()).not.toBeChecked()
    // Only sound was chosen, so only sound is said to have failed.
    expect(probe.feedback?.unsaved).toEqual({ sound: true, vibration: false })
    const line = 'This browser could not save the sound setting on this device, so sound stays off.'
    // Beside the settings, and said once by the region.
    expect(screen.getByRole('group', { name: 'Sound and motion' })).toHaveTextContent(line)
    expect(document.querySelector('[data-sound-status]')?.textContent).toBe(line)
    expect(speaker()).toHaveAttribute('title', line)
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('follow a change made in another tab', () => {
    renderSound()
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(true)
  })

  it('offer sound once, ever, to this learner on this device: shown with the first event that claims it, made once seen, and to none after', () => {
    const view = renderSound()
    act(() => {
      probe.feedback?.claimOffer('answer:first')
      probe.feedback?.claimOffer('answer:second')
    })
    expect(probe.feedback?.offerFor).toBe('answer:first')
    // Claimed is not made: only seen (or answered) is.
    expect(window.localStorage.getItem(OFFER_STORAGE_KEY)).toBeNull()
    act(() => {
      probe.feedback?.offerSeen('answer:first')
    })
    expect(window.localStorage.getItem(OFFER_STORAGE_KEY)).toBe('made')
    view.unmount()
    renderSound()
    act(() => {
      probe.feedback?.claimOffer('answer:third')
    })
    expect(probe.feedback?.offerFor).toBeNull()
  })

  it('make the offer again with the next event when it left the screen unseen', () => {
    renderSound()
    act(() => {
      probe.feedback?.claimOffer('answer:first')
    })
    act(() => {
      probe.feedback?.releaseOffer('answer:first')
    })
    expect(probe.feedback?.offerFor).toBeNull()
    act(() => {
      probe.feedback?.claimOffer('answer:second')
    })
    expect(probe.feedback?.offerFor).toBe('answer:second')
  })

  it('count a setting the learner changed themselves as the offer answered', async () => {
    renderSound()
    await userEvent.click(speaker())
    expect(window.localStorage.getItem(OFFER_STORAGE_KEY)).toBe('made')
  })

  it('belong to the learner: on a shared device the next account hears nothing it did not turn on, and is offered the choice itself (the independent review of #32)', async () => {
    const first = renderSound('sub-first')
    await userEvent.click(speaker())
    expect(probe.feedback?.sound).toBe(true)
    first.unmount()
    renderSound('sub-next')
    expect(probe.feedback?.sound).toBe(false)
    act(() => {
      probe.feedback?.claimOffer('answer:a')
    })
    expect(probe.feedback?.offerFor).toBe('answer:a')
    // Signed out: no learner's entries stay on the device; another sign in keeps only its own.
    keepSoundSettingsOf('sub-next')
    expect(Object.keys(window.localStorage).filter((key) => key.includes('sub-first'))).toEqual([])
    keepSoundSettingsOf(null)
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith('phishai-sound:'))).toEqual([])
  })

  it('never change the device’s audio session: the app never asks to play over a silent switch (what iOS then does is for a real device to show)', async () => {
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

describe('consent at the moment of output (Codex’s review of #32)', () => {
  function vibrationDevice() {
    const vibrate = vi.fn<(pattern: number | number[]) => boolean>(() => true)
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    mockMatchMedia({ '(pointer: coarse)': true })
    return vibrate
  }
  const felt = (vibrate: ReturnType<typeof vi.fn>) => vibrate.mock.calls.filter(([pattern]) => pattern !== 0 && !(Array.isArray(pattern) && pattern.every((part) => part === 0)))

  it('plays no confirmation when sound and vibration are turned on while the synthesiser loads, then off again', async () => {
    const vibrate = vibrationDevice()
    const download = deferred()
    fetching.gate = download.promise
    renderSound()
    act(() => {
      probe.feedback?.setSound(true)
      probe.feedback?.setVibration(true)
    })
    act(() => {
      probe.feedback?.setSound(false)
      probe.feedback?.setVibration(false)
    })
    download.release()
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
  })

  it('suspends audio that resumes after sound was turned off, and plays nothing on it', async () => {
    const resumed = deferred()
    resumeGate = resumed.promise
    renderSound()
    act(() => {
      probe.feedback?.setSound(true)
    })
    act(() => {
      probe.feedback?.setSound(false)
    })
    resumed.release()
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
    expect(made[0]?.state).toBe('suspended')
  })

  it('cancels a confirmation on its way when the moment is skipped or the learner moves to another page', async () => {
    const download = deferred()
    fetching.gate = download.promise
    const view = renderSound()
    act(() => {
      probe.feedback?.setSound(true)
    })
    act(() => {
      probe.feedback?.stop()
    })
    download.release()
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
    // Sound stays on: a skip cancels what was on its way, not the setting.
    expect(probe.feedback?.sound).toBe(true)
    view.unmount()
  })

  it('cancels a confirmation on its way when the page changes', async () => {
    const download = deferred()
    fetching.gate = download.promise
    const view = render(
      <MotionProvider>
        <SoundProvider owner={LEARNER} place="/app/round" loadEngine={loadEngine}>
          <Probe />
        </SoundProvider>
      </MotionProvider>,
    )
    act(() => {
      probe.feedback?.setSound(true)
    })
    view.rerender(
      <MotionProvider>
        <SoundProvider owner={LEARNER} place="/app/progress" loadEngine={loadEngine}>
          <Probe />
        </SoundProvider>
      </MotionProvider>,
    )
    download.release()
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
  })

  it('never produces output while its setting is off, whatever the order of presses, toggles, late downloads, late resumes, skips and other tabs', async () => {
    // A seeded generator, so a failure names the sequence that produced it.
    let state = 0x5eed
    const random = () => {
      state = (state * 1664525 + 1013904223) >>> 0
      return state / 4294967296
    }
    for (let run = 0; run < 60; run++) {
      window.localStorage.clear()
      engine.play.mockReset()
      made = []
      const vibrate = vibrationDevice()
      const download = deferred()
      const resumed = deferred()
      fetching.gate = download.promise
      resumeGate = resumed.promise
      /** The settings as the learner left them, at every moment. */
      const truth = { sound: false, vibration: false }
      const steps: string[] = []
      const violations: string[] = []
      engine.play.mockImplementation((step: Step) => {
        if (!truth.sound) violations.push(`sound ${step} after ${steps.join(', ')}`)
      })
      vibrate.mockImplementation((pattern: number | number[]) => {
        const buzzes = Array.isArray(pattern) ? pattern.some((part, index) => index % 2 === 0 && part > 0) : pattern > 0
        if (buzzes && !truth.vibration) violations.push(`vibration after ${steps.join(', ')}`)
        return true
      })
      const view = renderSound()
      for (let step = 0; step < 14; step++) {
        const roll = random()
        await act(async () => {
          if (roll < 0.2) {
            truth.sound = !truth.sound
            steps.push(`sound ${truth.sound ? 'on' : 'off'}`)
            probe.feedback?.setSound(truth.sound)
          } else if (roll < 0.35) {
            truth.vibration = !truth.vibration
            steps.push(`vibration ${truth.vibration ? 'on' : 'off'}`)
            probe.feedback?.setVibration(truth.vibration)
          } else if (roll < 0.45) {
            steps.push('download arrives')
            download.release()
          } else if (roll < 0.55) {
            steps.push('audio resumes')
            resumed.release()
          } else if (roll < 0.7) {
            steps.push('a moment plays')
            probe.feedback?.play(random() < 0.5 ? 'tick' : 'glow', 0)
          } else if (roll < 0.8) {
            steps.push('skipped')
            probe.feedback?.stop()
          } else if (roll < 0.9) {
            steps.push('a press')
            fireEvent.pointerUp(window)
          } else if (roll < 0.95) {
            truth.sound = false
            steps.push('another tab turns sound off')
            window.localStorage.removeItem(SOUND_STORAGE_KEY)
            window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
          } else {
            // Its storage event is a task of its own, and an inactive page gets it late: none here.
            truth.sound = false
            truth.vibration = false
            steps.push('another tab turns both off, its event not yet delivered')
            window.localStorage.removeItem(SOUND_STORAGE_KEY)
            window.localStorage.removeItem(VIBRATION_STORAGE_KEY)
          }
          for (let turn = 0; turn < Math.floor(random() * 4); turn++) await Promise.resolve()
        })
      }
      download.release()
      resumed.release()
      await settle()
      view.unmount()
      expect(violations, `run ${String(run)}`).toEqual([])
    }
  })
})

describe('consent read from storage at the moment of output, across pages (Codex’s verification of #32)', () => {
  function vibrationDevice() {
    const vibrate = vi.fn<(pattern: number | number[]) => boolean>(() => true)
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    mockMatchMedia({ '(pointer: coarse)': true })
    return vibrate
  }
  const felt = (vibrate: ReturnType<typeof vi.fn>) => vibrate.mock.calls.filter(([pattern]) => pattern !== 0 && !(Array.isArray(pattern) && pattern.every((part) => part === 0)))

  /** Sound and vibration on, the audio running and the synthesiser loaded, as after a first press. */
  async function bothOn() {
    const vibrate = vibrationDevice()
    renderSound()
    await userEvent.click(speaker())
    await userEvent.click(screen.getByRole('switch', { name: 'Vibration' }))
    await waitFor(() => {
      expect(made[0]?.state).toBe('running')
    })
    await settle()
    engine.play.mockClear()
    vibrate.mockClear()
    return vibrate
  }

  it('plays nothing when another page turned both off and this one plays before the storage event arrives (Codex’s ordering)', async () => {
    const vibrate = await bothOn()
    // Another tab writes both off; this page's storage events are queued, not yet delivered.
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    window.localStorage.removeItem(VIBRATION_STORAGE_KEY)
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
    // And this page follows at once: its switches say off, and the audio is suspended.
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.vibration).toBe(false)
    expect(made[0]?.state).toBe('suspended')
    // The late events change nothing more.
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
      window.dispatchEvent(new StorageEvent('storage', { key: VIBRATION_STORAGE_KEY }))
      probe.feedback?.play('glow', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
  })

  it('plays nothing on a confirmation whose setting another page turned off meanwhile, its event not delivered', async () => {
    const vibrate = vibrationDevice()
    const download = deferred()
    fetching.gate = download.promise
    renderSound()
    act(() => {
      probe.feedback?.setSound(true)
      probe.feedback?.setVibration(true)
    })
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    window.localStorage.removeItem(VIBRATION_STORAGE_KEY)
    download.release()
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
  })

  it('follows the stored settings when the page is shown again (pageshow, or back from hidden), and suspends audio turned off meanwhile', async () => {
    await bothOn()
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    // A page kept in the back/forward cache, or a hidden tab, may never get the event: it reads storage as it returns.
    act(() => {
      window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
    })
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.vibration).toBe(true)
    expect(made[0]?.state).toBe('suspended')
    window.localStorage.removeItem(VIBRATION_STORAGE_KEY)
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' })
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    Reflect.deleteProperty(document, 'visibilityState')
    expect(probe.feedback?.vibration).toBe(false)
  })

  it('treats a setting as off whenever storage cannot be read at the moment of output, and shows it off', async () => {
    const vibrate = vibrationDevice()
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    window.localStorage.setItem(VIBRATION_STORAGE_KEY, 'on')
    renderSound()
    fireEvent.pointerUp(window)
    await waitFor(() => {
      expect(made[0]?.state).toBe('running')
    })
    await settle()
    engine.play.mockClear()
    vibrate.mockClear()
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
    expect(speaker()).not.toBeChecked()
    expect(probe.feedback?.vibration).toBe(false)
    expect(made[0]?.state).toBe('suspended')
  })

  it('never brings back a withdrawal it saw: off in another tab, then storage fails, and nothing plays (Codex’s third pass, first reproduction)', async () => {
    const vibrate = await bothOn()
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    window.localStorage.removeItem(VIBRATION_STORAGE_KEY)
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
      window.dispatchEvent(new StorageEvent('storage', { key: VIBRATION_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(false)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    fireEvent.pointerUp(window)
    await settle()
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.vibration).toBe(false)
  })

  it('plays nothing after its own unsaved choice once storage works and says off (Codex’s third pass, second reproduction)', async () => {
    const vibrate = vibrationDevice()
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    renderSound()
    await userEvent.click(speaker())
    await userEvent.click(screen.getByRole('switch', { name: 'Vibration' }))
    write.mockRestore()
    // Another tab turns both on, then off, and both events arrive.
    for (const value of ['on', null] as const) {
      for (const key of [SOUND_STORAGE_KEY, VIBRATION_STORAGE_KEY]) {
        if (value) window.localStorage.setItem(key, value)
        else window.localStorage.removeItem(key)
        act(() => {
          window.dispatchEvent(new StorageEvent('storage', { key }))
        })
      }
    }
    await settle()
    engine.play.mockClear()
    vibrate.mockClear()
    act(() => {
      probe.feedback?.play('glow', 0)
    })
    expect(engine.play).not.toHaveBeenCalled()
    expect(felt(vibrate)).toEqual([])
  })

  it('outputs only when the setting last saved is on and readable at that moment, whatever two tabs, their events and storage failures do', async () => {
    // The real storage of this page and the other tab (one origin), reached past the failures the test makes.
    const realGet = Storage.prototype.getItem.bind(window.localStorage)
    const realSet = Storage.prototype.setItem.bind(window.localStorage)
    const realRemove = Storage.prototype.removeItem.bind(window.localStorage)
    let state = 0xc0de
    const random = () => {
      state = (state * 1664525 + 1013904223) >>> 0
      return state / 4294967296
    }
    for (let run = 0; run < 60; run++) {
      window.localStorage.clear()
      engine.play.mockReset()
      made = []
      const vibrate = vibrationDevice()
      const failing = { reads: false, writes: false }
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation((key: string) => {
        if (failing.reads) throw new Error('blocked')
        return realGet(key)
      })
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
        if (failing.writes) throw new Error('full')
        realSet(key, value)
      })
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation((key: string) => {
        if (failing.writes) throw new Error('blocked')
        realRemove(key)
      })
      /** What may be output now: the last value saved is on, and storage can be read. */
      const allowed = (key: string) => !failing.reads && realGet(key) === 'on'
      const steps: string[] = []
      const violations: string[] = []
      engine.play.mockImplementation((step: Step) => {
        if (!allowed(SOUND_STORAGE_KEY)) violations.push(`sound ${step} after ${steps.join(', ')}`)
      })
      vibrate.mockImplementation((pattern: number | number[]) => {
        const buzzes = Array.isArray(pattern) ? pattern.some((part, index) => index % 2 === 0 && part > 0) : pattern > 0
        if (buzzes && !allowed(VIBRATION_STORAGE_KEY)) violations.push(`vibration after ${steps.join(', ')}`)
        return true
      })
      /** Events another tab's writes have queued for this page, not yet delivered. */
      const queued: string[] = []
      const view = renderSound()
      for (let step = 0; step < 16; step++) {
        const roll = random()
        await act(async () => {
          const key = random() < 0.5 ? SOUND_STORAGE_KEY : VIBRATION_STORAGE_KEY
          const name = key === SOUND_STORAGE_KEY ? 'sound' : 'vibration'
          if (roll < 0.2) {
            const on = random() < 0.6
            steps.push(`here: ${name} ${on ? 'on' : 'off'}`)
            if (key === SOUND_STORAGE_KEY) probe.feedback?.setSound(on)
            else probe.feedback?.setVibration(on)
          } else if (roll < 0.35) {
            const on = random() < 0.5
            steps.push(`other tab: ${name} ${on ? 'on' : 'off'}`)
            if (on) realSet(key, 'on')
            else realRemove(key)
            queued.push(key)
          } else if (roll < 0.45) {
            steps.push('queued events delivered')
            for (const waiting of queued.splice(0)) window.dispatchEvent(new StorageEvent('storage', { key: waiting }))
          } else if (roll < 0.55) {
            failing.reads = !failing.reads
            steps.push(`reads ${failing.reads ? 'fail' : 'work'}`)
          } else if (roll < 0.65) {
            failing.writes = !failing.writes
            steps.push(`writes ${failing.writes ? 'fail' : 'work'}`)
          } else if (roll < 0.85) {
            steps.push('a moment plays')
            probe.feedback?.play(random() < 0.5 ? 'tick' : 'glow', 0)
          } else if (roll < 0.95) {
            steps.push('a press')
            fireEvent.pointerUp(window)
          } else {
            steps.push('page shown again')
            window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
          }
          for (let turn = 0; turn < Math.floor(random() * 4); turn++) await Promise.resolve()
        })
      }
      await settle()
      view.unmount()
      vi.restoreAllMocks()
      expect(violations, `run ${String(run)}`).toEqual([])
    }
  })
})

describe('a synthesiser that cannot be downloaded (Codex’s review of #32)', () => {
  it('is reported, never thrown, and tried again on the next press', async () => {
    fetching.fail = 1
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    await settle()
    expect(probe.feedback?.unavailable).toBe(true)
    expect(speaker()).toHaveAttribute('title', 'Sound could not load. It tries again with your next press.')
    fireEvent.pointerUp(window)
    await settle()
    expect(probe.feedback?.unavailable).toBe(false)
    act(() => {
      probe.feedback?.play('tick', 0)
    })
    expect(engine.play).toHaveBeenCalledWith('tick', 0, [])
  })

  it('leaves vibration’s confirmation silent and recoverable too', async () => {
    const vibrate = vi.fn(() => true)
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    mockMatchMedia({ '(pointer: coarse)': true })
    fetching.fail = 1
    renderSound()
    act(() => {
      probe.feedback?.setVibration(true)
    })
    await settle()
    expect(probe.feedback?.unavailable).toBe(true)
    expect(vibrate).not.toHaveBeenCalled()
    act(() => {
      probe.feedback?.setVibration(false)
    })
    act(() => {
      probe.feedback?.setVibration(true)
    })
    await settle()
    expect(vibrate).toHaveBeenCalledWith([10])
  })
})

describe('the line that a setting could not be saved (Codex’s fourth pass on #32)', () => {
  const group = () => screen.getByRole('group', { name: 'Sound and motion' })
  function vibrationDevice() {
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vi.fn(() => true) })
    mockMatchMedia({ '(pointer: coarse)': true })
  }

  it('goes once storage can be read again: on, read failure, storage back, the page shown again', () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    expect(probe.feedback?.sound).toBe(true)
    const read = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    act(() => {
      window.dispatchEvent(new Event('pageshow'))
    })
    expect(probe.feedback?.sound).toBe(false)
    expect(group()).toHaveTextContent(unsavedLine({ sound: true, vibration: false }) ?? 'missing')
    read.mockRestore()
    act(() => {
      window.dispatchEvent(new Event('pageshow'))
    })
    // Read again: sound is on, as stored, and nothing says otherwise.
    expect(probe.feedback?.sound).toBe(true)
    expect(probe.feedback?.unsaved).toEqual({ sound: false, vibration: false })
    expect(group()).not.toHaveTextContent('could not save')
    expect(speaker()).not.toHaveAttribute('title')
  })

  it('names only the setting that failed: vibration not saved while sound plays on', async () => {
    vibrationDevice()
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    const realSet = Storage.prototype.setItem.bind(window.localStorage)
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
      if (key === VIBRATION_STORAGE_KEY) throw new Error('full')
      realSet(key, value)
    })
    renderSound()
    await userEvent.click(screen.getByRole('switch', { name: 'Vibration' }))
    expect(probe.feedback?.vibration).toBe(false)
    expect(probe.feedback?.sound).toBe(true)
    expect(probe.feedback?.unsaved).toEqual({ sound: false, vibration: true })
    expect(group()).toHaveTextContent('This browser could not save the vibration setting on this device, so vibration stays off.')
    expect(group()).not.toHaveTextContent(/sound (?:and vibration )?stays? off/i)
    // Sound is not blamed: its own speaker carries no warning.
    expect(speaker()).not.toHaveAttribute('title')
  })

  it('goes once the failed setting is saved after all', async () => {
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    renderSound()
    await userEvent.click(speaker())
    expect(group()).toHaveTextContent(unsavedLine({ sound: true, vibration: false }) ?? 'missing')
    write.mockRestore()
    await userEvent.click(speaker())
    expect(probe.feedback?.sound).toBe(true)
    expect(group()).not.toHaveTextContent('could not save')
  })

  it('goes when a read finds the on that could not be saved here saved after all (Codex’s review of #38): the switch and the line never disagree', async () => {
    const realSet = Storage.prototype.setItem.bind(window.localStorage)
    const write = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('full')
    })
    renderSound()
    await userEvent.click(speaker())
    expect(probe.feedback?.sound).toBe(false)
    expect(probe.feedback?.unsaved.sound).toBe(true)
    // Storage recovers, and another tab saves sound on.
    write.mockRestore()
    realSet(SOUND_STORAGE_KEY, 'on')
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(true)
    expect(probe.feedback?.unsaved).toEqual({ sound: false, vibration: false })
    expect(group()).not.toHaveTextContent('could not save')
    expect(speaker()).not.toHaveAttribute('title')
    // Off again in the other tab: off, and nothing about a save that failed long ago comes back.
    window.localStorage.removeItem(SOUND_STORAGE_KEY)
    act(() => {
      window.dispatchEvent(new StorageEvent('storage', { key: SOUND_STORAGE_KEY }))
    })
    expect(probe.feedback?.sound).toBe(false)
    expect(group()).not.toHaveTextContent('could not save')
  })

  it('says only what holds, in two tabs, whatever toggles, storage failures, recoveries and late events do; and output still needs the stored setting on at that moment', async () => {
    vibrationDevice()
    const vibrate = vi.fn<(pattern: number | number[]) => boolean>(() => true)
    Object.defineProperty(navigator, 'vibrate', { configurable: true, value: vibrate })
    const realGet = Storage.prototype.getItem.bind(window.localStorage)
    const realSet = Storage.prototype.setItem.bind(window.localStorage)
    const realRemove = Storage.prototype.removeItem.bind(window.localStorage)
    let state = 0x5eed
    const random = () => {
      state = (state * 1664525 + 1013904223) >>> 0
      return state / 4294967296
    }
    const KINDS = ['sound', 'vibration'] as const
    for (let run = 0; run < 40; run++) {
      window.localStorage.clear()
      engine.play.mockReset()
      vibrate.mockReset()
      made = []
      const failing = { reads: false, writes: false }
      vi.spyOn(Storage.prototype, 'getItem').mockImplementation((key: string) => {
        if (failing.reads) throw new Error('blocked')
        return realGet(key)
      })
      vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
        if (failing.writes) throw new Error('full')
        realSet(key, value)
      })
      vi.spyOn(Storage.prototype, 'removeItem').mockImplementation((key: string) => {
        if (failing.writes) throw new Error('blocked')
        realRemove(key)
      })
      const allowed = (key: string) => !failing.reads && realGet(key) === 'on'
      const steps: string[] = []
      const violations: string[] = []
      engine.play.mockImplementation((step: Step) => {
        if (!allowed(SOUND_STORAGE_KEY)) violations.push(`sound ${step} after ${steps.join(', ')}`)
      })
      vibrate.mockImplementation((pattern: number | number[]) => {
        const buzzes = Array.isArray(pattern) ? pattern.some((part, index) => index % 2 === 0 && part > 0) : pattern > 0
        if (buzzes && !allowed(VIBRATION_STORAGE_KEY)) violations.push(`vibration after ${steps.join(', ')}`)
        return true
      })
      // Two tabs of one learner: each its own provider, sharing the one storage. A storage event
      // reaches both here (a browser skips the tab that wrote; reading its own write again is harmless).
      const tabs = [0, 1].map(() => {
        const seen: { feedback: Feedback | null } = { feedback: null }
        function TabProbe() {
          const value = useFeedback()
          useLayoutEffect(() => {
            seen.feedback = value
          })
          return null
        }
        const view = render(
          <MotionProvider>
            <SoundProvider owner={LEARNER} loadEngine={loadEngine}>
              <TabProbe />
              <SoundToggle />
              <SoundAndMotion action="" />
            </SoundProvider>
          </MotionProvider>,
        )
        return { seen, view }
      })
      const queued: string[] = []
      /** What each tab says against what it does: a switch that is on is never said to stay off. */
      const check = () => {
        tabs.forEach(({ seen, view }, at) => {
          const feedback = seen.feedback
          if (!feedback) return
          const scope = within(view.container)
          const line = unsavedLine(feedback.unsaved)
          const footer = scope.getByRole('group', { name: 'Sound and motion' })
          for (const kind of KINDS) {
            const on = feedback[kind]
            const name = kind === 'sound' ? 'Sound' : 'Vibration'
            for (const control of scope.getAllByRole('switch', { name })) {
              if ((control.getAttribute('aria-checked') === 'true') !== on) violations.push(`tab ${String(at)}: ${name} switch is not ${on ? 'on' : 'off'} after ${steps.join(', ')}`)
            }
            if (feedback.unsaved[kind] && on) violations.push(`tab ${String(at)}: ${kind} on but said to stay off after ${steps.join(', ')}`)
          }
          const said = footer.textContent ?? ''
          if (line === null ? said.includes('could not save') : !said.includes(line)) violations.push(`tab ${String(at)}: the line is not "${line ?? 'none'}" after ${steps.join(', ')}`)
          const title = scope.getAllByRole('switch', { name: 'Sound' })[0]?.getAttribute('title') ?? ''
          if (title.includes('could not save') && feedback.sound) violations.push(`tab ${String(at)}: the speaker says sound stays off while on after ${steps.join(', ')}`)
        })
      }
      for (let step = 0; step < 18; step++) {
        const roll = random()
        await act(async () => {
          const kind = random() < 0.5 ? 'sound' : 'vibration'
          const key = kind === 'sound' ? SOUND_STORAGE_KEY : VIBRATION_STORAGE_KEY
          const at = random() < 0.5 ? 0 : 1
          const feedback = tabs[at]?.seen.feedback
          if (roll < 0.3) {
            const on = random() < 0.6
            steps.push(`tab ${String(at)}: ${kind} ${on ? 'on' : 'off'}`)
            const before = realGet(key)
            if (kind === 'sound') feedback?.setSound(on)
            else feedback?.setVibration(on)
            if (realGet(key) !== before) queued.push(key)
          } else if (roll < 0.42) {
            steps.push('events delivered')
            for (const waiting of queued.splice(0)) window.dispatchEvent(new StorageEvent('storage', { key: waiting }))
          } else if (roll < 0.54) {
            failing.reads = !failing.reads
            steps.push(`reads ${failing.reads ? 'fail' : 'work'}`)
          } else if (roll < 0.68) {
            failing.writes = !failing.writes
            steps.push(`writes ${failing.writes ? 'fail' : 'work'}`)
          } else if (roll < 0.82) {
            steps.push(`tab ${String(at)}: a moment plays`)
            feedback?.play(random() < 0.5 ? 'tick' : 'glow', 0)
          } else if (roll < 0.9) {
            steps.push('a press')
            fireEvent.pointerUp(window)
          } else {
            steps.push('shown again')
            window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))
          }
          for (let turn = 0; turn < Math.floor(random() * 4); turn++) await Promise.resolve()
        })
        check()
      }
      await settle()
      check()
      for (const { view } of tabs) view.unmount()
      vi.restoreAllMocks()
      expect(violations, `run ${String(run)}`).toEqual([])
    }
  })

  it('words each case for what failed', () => {
    expect(unsavedLine({ sound: false, vibration: false })).toBeNull()
    expect(unsavedLine({ sound: true, vibration: false })).toBe('This browser could not save the sound setting on this device, so sound stays off.')
    expect(unsavedLine({ sound: false, vibration: true })).toBe('This browser could not save the vibration setting on this device, so vibration stays off.')
    expect(unsavedLine({ sound: true, vibration: true })).toBe('This browser could not save the sound and vibration settings on this device, so both stay off.')
  })
})
