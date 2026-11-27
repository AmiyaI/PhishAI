import { describe, expect, it, vi } from 'vitest'
import { asContext, FakeAudioContext } from '../../test/fakeAudio.ts'
import { LADDER } from '../ladder.ts'
import { SAMPLES } from './bank.ts'
import { createEngine, GRACE_MS, RETRY_MS, type SampleData } from './engine.ts'
import { liftSemitones, zoneOf } from './sampler.ts'

/** Every recording, as tiny stand in bytes (the fake context decodes anything that is not empty). */
const DATA: SampleData = Object.fromEntries(SAMPLES.map((sample) => [sample.id, 'data:audio/mpeg;base64,AAAA']))

function deferred<T>() {
  let resolve: (value: T) => void = () => undefined
  let reject: (reason: unknown) => void = () => undefined
  const promise = new Promise<T>((yes, no) => {
    resolve = yes
    reject = no
  })
  return { promise, resolve, reject }
}

/** Lets the load and the decodes run. */
async function settle() {
  for (let turn = 0; turn < 10; turn++) await Promise.resolve()
}

describe('the reward sounds’ engine', () => {
  it('fetches and decodes the recordings once, when it is made, and plays a step from them, retuned and in time', async () => {
    const context = new FakeAudioContext()
    const loadSamples = vi.fn(() => Promise.resolve(DATA))
    const engine = createEngine(asContext(context), { loadSamples })
    expect(loadSamples).toHaveBeenCalledTimes(1)
    await settle()
    expect(context.decodes).toBe(new Set(SAMPLES.map((sample) => sample.id)).size)
    context.currentTime = 3
    engine.play('tick', 2)
    engine.play('tick', 3)
    expect(loadSamples).toHaveBeenCalledTimes(1)
    expect(context.decodes).toBe(new Set(SAMPLES.map((sample) => sample.id)).size)
    // Each play is one glass tap, a few milliseconds ahead, skipping the decoder's padding, retuned to the run's note.
    expect(context.started).toHaveLength(2)
    const tick = LADDER.tick.sound.notes[0]?.pitch ?? 0
    for (const [index, lift] of [2, 3].entries()) {
      const started = context.started[index]
      expect(started?.at).toBeCloseTo(3.01, 6)
      expect(started?.offset).toBeGreaterThan(0)
      expect(started?.offset).toBeLessThan(0.006)
      expect(started?.rate).toBeCloseTo(zoneOf('glass', tick + liftSemitones(lift)).rate, 9)
    }
  })

  it('sequences a phrase: round complete’s notes start at their own times', async () => {
    const context = new FakeAudioContext()
    const engine = createEngine(asContext(context), { loadSamples: () => Promise.resolve(DATA) })
    await settle()
    engine.play('glow', 0)
    const starts = context.started.map((started) => Math.round((started.at - 0.01) * 1000))
    expect(starts).toEqual(LADDER.glow.sound.notes.map((note) => note.at))
  })

  it('plays nothing while the audio is not running, and never later', async () => {
    const context = new FakeAudioContext()
    context.state = 'suspended'
    const engine = createEngine(asContext(context), { loadSamples: () => Promise.resolve(DATA) })
    await settle()
    engine.play('tick', 0)
    context.state = 'running'
    await settle()
    expect(context.started).toEqual([])
  })

  it('holds a sound asked for while the recordings decode, and plays it as they arrive when that is in time and still allowed', async () => {
    let now = 0
    const load = deferred<SampleData>()
    const context = new FakeAudioContext()
    const allowed = vi.fn(() => true)
    const engine = createEngine(asContext(context), { loadSamples: () => load.promise, allowed, now: () => now })
    engine.play('tick', 0)
    expect(context.started).toEqual([])
    now = GRACE_MS
    load.resolve(DATA)
    await settle()
    expect(allowed).toHaveBeenCalledTimes(1)
    expect(context.started).toHaveLength(1)
  })

  it('drops a held sound that would be late, one no longer allowed, and one stopped (a skip, sound turned off)', async () => {
    for (const how of ['late', 'refused', 'stopped'] as const) {
      let now = 0
      const load = deferred<SampleData>()
      const context = new FakeAudioContext()
      const engine = createEngine(asContext(context), { loadSamples: () => load.promise, allowed: () => how !== 'refused', now: () => now })
      engine.play('glint', 0)
      if (how === 'late') now = GRACE_MS + 1
      if (how === 'stopped') engine.stop()
      load.resolve(DATA)
      await settle()
      expect(context.started, how).toEqual([])
      // Once they are in, the next sound plays at once.
      engine.play('tick', 0)
      expect(context.started, how).toHaveLength(1)
    }
  })

  it('stays silent when the recordings cannot be fetched, and tries again with a sound asked for later', async () => {
    let now = 0
    const context = new FakeAudioContext()
    const loadSamples = vi.fn().mockRejectedValueOnce(new TypeError('Failed to fetch dynamically imported module')).mockResolvedValue(DATA)
    const engine = createEngine(asContext(context), { loadSamples, now: () => now })
    await settle()
    expect(() => {
      engine.play('tick', 0)
    }).not.toThrow()
    await settle()
    expect(context.started).toEqual([])
    // Not straight away: a page that cannot fetch is not hammered.
    now = RETRY_MS - 1
    engine.play('tick', 0)
    await settle()
    expect(loadSamples).toHaveBeenCalledTimes(1)
    // Later, the next sound asked for loads them again, and plays as they arrive.
    now = RETRY_MS + 10
    engine.play('tick', 0)
    await settle()
    expect(loadSamples).toHaveBeenCalledTimes(2)
    expect(context.started).toHaveLength(1)
  })

  it('stays silent when a recording cannot be decoded, without throwing', async () => {
    const context = new FakeAudioContext()
    context.failDecode = true
    const engine = createEngine(asContext(context), { loadSamples: () => Promise.resolve(DATA) })
    await settle()
    engine.play('spectrum', 0)
    await settle()
    expect(context.started).toEqual([])
  })

  it('never plays one sound three times in a row: a third run of the same tick is a degree higher', async () => {
    const context = new FakeAudioContext()
    const engine = createEngine(asContext(context), { loadSamples: () => Promise.resolve(DATA) })
    await settle()
    for (let time = 0; time < 3; time++) engine.play('tick', 0)
    const rates = context.started.map((started) => started.rate)
    expect(rates[0]).toBe(rates[1])
    expect(rates[2]).toBeGreaterThan(rates[1] ?? Infinity)
  })
})
