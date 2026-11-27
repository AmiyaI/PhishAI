import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mockMatchMedia } from '../../test/media.ts'
import { FakeAudioContext } from '../../test/fakeAudio.ts'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { SAMPLES } from './bank.ts'
import { SoundToggle } from './SoundControls.tsx'
import { SoundProvider } from './SoundProvider.tsx'
import { soundKeys } from './soundStore.ts'

/**
 * The recordings' chunk (sampleData.ts), as the real engine (engine.ts) imports it: counted when
 * it is fetched, so a test can say nothing of it was before the learner turned sound on and pressed.
 */
const recordings = vi.hoisted(() => ({ fetched: 0 }))
vi.mock('./sampleData.ts', async () => {
  recordings.fetched += 1
  const { SAMPLES: bank } = await import('./bank.ts')
  return { SAMPLE_DATA: Object.fromEntries(bank.map((sample) => [sample.id, 'data:audio/mpeg;base64,AAAA'])) }
})

const LEARNER = 'sub-learner'
const { sound: SOUND_STORAGE_KEY } = soundKeys(LEARNER)

/** Every AudioContext the page made. */
let made: FakeAudioContext[] = []
class CountedContext extends FakeAudioContext {
  constructor() {
    super()
    this.state = 'suspended'
    made.push(this)
  }
}

function renderSound() {
  return render(
    <MotionProvider>
      <SoundProvider owner={LEARNER}>
        <SoundToggle />
      </SoundProvider>
    </MotionProvider>,
  )
}

/** Lets the downloads, the resume and the decodes run. */
async function settle() {
  await act(async () => {
    for (let turn = 0; turn < 20; turn++) await new Promise((resolve) => setTimeout(resolve, 0))
  })
}

beforeEach(() => {
  made = []
  mockMatchMedia()
  vi.stubGlobal('AudioContext', CountedContext)
})

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

// One file, one module registry: the cases run in order, and the chunk, once fetched, stays.
describe('the reward sounds’ recordings (the real engine)', () => {
  it('are not fetched, and no audio context is made, while sound is off, however much the learner presses', async () => {
    renderSound()
    fireEvent.pointerDown(window)
    fireEvent.click(window)
    fireEvent.keyDown(window, { key: 'Enter' })
    await settle()
    expect(made).toHaveLength(0)
    expect(recordings.fetched).toBe(0)
  })

  it('are not fetched with sound on from an earlier visit until the learner presses; then once, and every one decoded', async () => {
    window.localStorage.setItem(SOUND_STORAGE_KEY, 'on')
    renderSound()
    await settle()
    // The engine's own code may arrive ahead (sound is on), but not the recordings, and no context.
    expect(made).toHaveLength(0)
    expect(recordings.fetched).toBe(0)
    fireEvent.pointerDown(window)
    await settle()
    expect(made).toHaveLength(1)
    await waitFor(() => {
      expect(recordings.fetched).toBe(1)
    })
    await waitFor(() => {
      expect(made[0]?.decodes).toBe(new Set(SAMPLES.map((sample) => sample.id)).size)
    })
    fireEvent.pointerDown(window)
    await settle()
    expect(recordings.fetched).toBe(1)
    expect(made).toHaveLength(1)
  })

  it('play the confirmation tick from the recordings when sound is turned on with a press', async () => {
    renderSound()
    await userEvent.click(screen.getByRole('switch', { name: 'Sound' }))
    await settle()
    expect(made).toHaveLength(1)
    // The recordings decode within the grace a held sound waits for, so the first sound after turning sound on is not lost.
    await waitFor(() => {
      expect(made[0]?.started.length).toBeGreaterThan(0)
    })
  })
})
