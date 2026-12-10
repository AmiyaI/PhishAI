// The panel's wiring to the focus sound: the press that starts or resumes a FOCUS phase primes the audio inside
// that press, before the timer starts; nothing else does. The sound's own decisions are in useFocusSound.test.tsx.
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { FocusPanel } from './FocusPanel.tsx'
import type { Phase } from './timer.ts'
import type { FocusSound } from './useFocusSound.ts'
import type { FocusTimer } from './useFocusTimer.ts'

function setup({ phase = 'focus', status = 'ready', waiting = false }: { phase?: Phase; status?: FocusTimer['status']; waiting?: boolean } = {}) {
  const calls: string[] = []
  const timer = {
    timer: { seq: 1, phase, block: 1, total: 1_500_000, left: 1_500_000, running: status === 'running', auto: false },
    status,
    left: 1_500_000,
    lengths: { focus: 25, short: 5, long: 15, every: 4 },
    timerSaved: true,
    lengthsSaved: true,
    said: '',
    startTimer: vi.fn(() => calls.push('start')),
    pauseTimer: vi.fn(() => calls.push('pause')),
    skipPhase: vi.fn(),
    resetTimer: vi.fn(),
    announce: vi.fn(),
    setLength: vi.fn(),
  } as unknown as FocusTimer
  const sound: FocusSound = {
    on: true,
    muted: false,
    waiting,
    mix: { kind: 'brown', volume: 60 },
    unsaved: false,
    unsavedOff: false,
    mixUnsaved: false,
    unavailable: false,
    setOn: vi.fn(() => true),
    prime: vi.fn(() => calls.push('prime')),
    setKind: vi.fn(),
    setVolume: vi.fn(),
  }
  render(<FocusPanel id="panel" timer={timer} sound={sound} onClose={vi.fn()} />)
  return { calls, sound }
}

describe('the focus panel and the focus sound', () => {
  it('primes the audio in the Start press, before the timer starts', async () => {
    const { calls } = setup()
    await userEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(calls).toEqual(['prime', 'start'])
  })

  it('primes it in the Resume press from paused, before the timer starts', async () => {
    const { calls } = setup({ status: 'paused' })
    await userEvent.click(screen.getByRole('button', { name: 'Resume' }))
    expect(calls).toEqual(['prime', 'start'])
  })

  it.each(['short', 'long'] as const)('primes nothing when Start begins a %s break: nothing there plays', async (phase) => {
    const { calls, sound } = setup({ phase })
    await userEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(calls).toEqual(['start'])
    expect(sound.prime).not.toHaveBeenCalled()
  })

  it('primes nothing on Pause', async () => {
    const { calls } = setup({ status: 'running' })
    await userEvent.click(screen.getByRole('button', { name: 'Pause' }))
    expect(calls).toEqual(['pause'])
  })

  it('says, beside the focus sound, that it starts with the next press only while it is waiting for one', () => {
    const view = setup({ status: 'running', waiting: true })
    expect(screen.getByText('The sound starts with your next press.')).toBeInTheDocument()
    view.calls.length = 0
  })

  it('says nothing of the kind otherwise', () => {
    setup({ status: 'running' })
    expect(screen.queryByText(/starts with your next press/)).toBeNull()
  })
})
