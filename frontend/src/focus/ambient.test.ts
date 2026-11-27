import { describe, expect, it } from 'vitest'
import { createBed, seeded, volumeGain } from './ambient.ts'

/** Just enough Web Audio to build a bed and see when each drop is started. */
function fakeContext() {
  const starts: number[] = []
  const state = { currentTime: 0 }
  const param = () => ({ value: 0, setValueAtTime: () => undefined, linearRampToValueAtTime: () => undefined, exponentialRampToValueAtTime: () => undefined })
  const node = (extra: Record<string, unknown> = {}): Record<string, unknown> => {
    const self: Record<string, unknown> = {
      connect: (to: unknown) => to,
      disconnect: () => undefined,
      start: () => undefined,
      stop: () => undefined,
      gain: param(),
      frequency: param(),
      Q: param(),
      pan: param(),
      ...extra,
    }
    return self
  }
  const context = {
    sampleRate: 8000,
    get currentTime() {
      return state.currentTime
    },
    destination: node(),
    createBuffer: (_channels: number, length: number, rate: number) => ({ duration: length / rate, getChannelData: () => new Float32Array(length) }),
    createBufferSource: () => node({ start: (at: number) => starts.push(at) }),
    createGain: () => node(),
    createBiquadFilter: () => node(),
    createIIRFilter: () => node(),
    createOscillator: () => node(),
    createStereoPanner: () => node(),
  }
  return { context: context as unknown as BaseAudioContext, starts, state }
}

describe('rain', () => {
  it('drops about eleven a second, spread out, never before now', () => {
    const { context, starts, state } = fakeContext()
    const bed = createBed(context, 'rain', 3)
    // The looping sources start once each; only the drops are counted from here.
    starts.length = 0
    state.currentTime = 10
    bed.schedule(20)
    expect(starts.length).toBeGreaterThan(60)
    expect(starts.length).toBeLessThan(200)
    expect(Math.min(...starts)).toBeGreaterThanOrEqual(10)
    expect(new Set(starts).size).toBe(starts.length)
  })

  it('drops that fell due while the scheduler was held up are discarded, never played at once', () => {
    const { context, starts, state } = fakeContext()
    const bed = createBed(context, 'rain', 3)
    state.currentTime = 1
    bed.schedule(1.75)
    starts.length = 0
    // The page was busy for a minute: the clock ran on, the scheduler did not.
    state.currentTime = 61
    bed.schedule(61.75)
    expect(starts.length).toBeLessThan(25)
    expect(Math.min(...starts)).toBeGreaterThanOrEqual(61)
    // No two drops at the same instant.
    expect(new Set(starts).size).toBe(starts.length)
  })

  it('brown and pink have no drops to schedule', () => {
    for (const kind of ['brown', 'pink'] as const) {
      const { context, starts, state } = fakeContext()
      const bed = createBed(context, kind, 3)
      starts.length = 0
      state.currentTime = 5
      bed.schedule(10)
      expect(starts).toEqual([])
    }
  })
})

describe('the volume and the random source', () => {
  it('is a square law, silent at zero and kept in range', () => {
    expect(volumeGain(0)).toBe(0)
    expect(volumeGain(100)).toBe(1)
    expect(volumeGain(50)).toBeCloseTo(0.25)
    expect(volumeGain(-5)).toBe(0)
    expect(volumeGain(400)).toBe(1)
  })

  it('is the same every time from the same seed', () => {
    const a = seeded(5)
    const b = seeded(5)
    expect([a(), a(), a()]).toEqual([b(), b(), b()])
  })
})
