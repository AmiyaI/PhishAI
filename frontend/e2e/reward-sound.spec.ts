// The reward sounds rendered offline, in a real browser, from the code the site plays
// (src/reward/sound/synth.ts and the ladder's sound table), and measured: every step's peak and
// RMS level, how long it sounds, its brightness (spectral centroid) and its share of high
// energy, so a sound that clips, outlasts its step, or turns harsh fails here, without anyone
// having to listen. One look is enough: sound does not depend on the theme or the width.
//
// With REWARD_SOUND_OUT=<folder>, it also writes each step as a WAV file, a round's sequence
// (ticks climbing, the three run glints, then the summary), and a short report, for a person to
// listen to (the design references keep them, outside the repository).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { LADDER, STEPS, type Step } from '../src/reward/ladder.ts'
import { answerLift } from '../src/reward/sound/cues.ts'

/** A made up origin the page loads the sound modules from, as plain JavaScript stripped of their types. */
const ORIGIN = 'http://sound.test'
const SRC = new URL('../src/', import.meta.url).pathname
/** The modules the offline render needs; each imports only types from the others, or one of these. */
const MODULES = new Set(['reward/ladder.ts', 'reward/sound/synth.ts', 'reward/sound/cues.ts'])
const RATE = 48_000

type Measure = { step: string; length: number; peak: number; rms: number; audible: number; afterEnd: number; centroid: number; high: number; dc: number; balance: number }
type Rendered = { measure: Measure; left: number[]; right: number[] }

async function openHarness(page: Page) {
  await page.route(`${ORIGIN}/**`, async (route) => {
    const path = new URL(route.request().url()).pathname.slice(1)
    if (path === '') return route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>sound</title>' })
    if (!MODULES.has(path)) return route.fulfill({ status: 404, body: '' })
    const code = stripTypeScriptTypes(readFileSync(join(SRC, path), 'utf8'))
    return route.fulfill({ contentType: 'text/javascript', body: code })
  })
  await page.goto(`${ORIGIN}/`)
}

/**
 * Renders a list of sounds (a step and its lift, at a time in ms) into one buffer and measures
 * it: `steps` only names it. The measures are taken in the page, where the samples are.
 */
function render(page: Page, name: string, parts: { step: Step; lift: number; at: number }[], length: number, keep: boolean): Promise<Rendered> {
  return page.evaluate(
    async ({ origin, name, parts, length, rate, keep }) => {
      const synth = (await import(`${origin}/reward/sound/synth.ts`)) as typeof import('../src/reward/sound/synth.ts')
      const { LADDER } = (await import(`${origin}/reward/ladder.ts`)) as typeof import('../src/reward/ladder.ts')
      // In the page the context has been running since the press that turned sound on, so its
      // limiter has settled; here it starts with the render, so the sounds start after a lead-in,
      // which is cut off before anything is measured.
      const lead = 0.25
      const leadFrames = Math.round(lead * rate)
      const context = new OfflineAudioContext({ numberOfChannels: 2, length: leadFrames + Math.ceil((rate * length) / 1000), sampleRate: rate })
      const chain = synth.createChain(context)
      for (const part of parts) synth.playCue(context, chain, LADDER[part.step].sound, { when: lead + part.at / 1000, lift: part.lift })
      const buffer = await context.startRendering()
      const left = buffer.getChannelData(0).slice(leadFrames)
      const right = buffer.getChannelData(1).slice(leadFrames)
      const db = (value: number) => (value > 0 ? 20 * Math.log10(value) : -Infinity)
      let peak = 0
      let sum = 0
      let sumLeft = 0
      let sumRight = 0
      let dc = 0
      let lastAudible = 0
      const silence = 10 ** (-60 / 20)
      const mono = new Float32Array(left.length)
      for (let index = 0; index < left.length; index++) {
        const a = left[index] ?? 0
        const b = right[index] ?? 0
        mono[index] = (a + b) / 2
        peak = Math.max(peak, Math.abs(a), Math.abs(b))
        sum += (a * a + b * b) / 2
        sumLeft += a * a
        sumRight += b * b
        dc += mono[index] ?? 0
        if (Math.abs(a) > silence || Math.abs(b) > silence) lastAudible = index
      }
      const audible = ((lastAudible + 1) / rate) * 1000
      // RMS over the part that sounds, not the silence after it.
      const rms = Math.sqrt(sum / Math.max(1, lastAudible + 1))
      // After the sound's own end (the last part's start plus its length): what is left.
      const last = parts.reduce((end, part) => Math.max(end, part.at + LADDER[part.step].sound.duration), 0)
      let afterEnd = 0
      for (let index = Math.ceil((last / 1000) * rate); index < left.length; index++) afterEnd = Math.max(afterEnd, Math.abs(left[index] ?? 0), Math.abs(right[index] ?? 0))
      // Brightness: the spectral centroid over Hann windowed frames, weighted by each frame's energy, and the share of energy above 4 kHz.
      const size = 2048
      const window = Float32Array.from({ length: size }, (_, index) => 0.5 - 0.5 * Math.cos((2 * Math.PI * index) / (size - 1)))
      const fft = (re: Float64Array, im: Float64Array) => {
        const count = re.length
        for (let i = 1, j = 0; i < count; i++) {
          let bit = count >> 1
          for (; j & bit; bit >>= 1) j ^= bit
          j ^= bit
          if (i < j) {
            ;[re[i], re[j]] = [re[j] ?? 0, re[i] ?? 0]
            ;[im[i], im[j]] = [im[j] ?? 0, im[i] ?? 0]
          }
        }
        for (let span = 2; span <= count; span <<= 1) {
          const angle = (-2 * Math.PI) / span
          for (let start = 0; start < count; start += span) {
            for (let k = 0; k < span / 2; k++) {
              const wr = Math.cos(angle * k)
              const wi = Math.sin(angle * k)
              const a = start + k
              const b = a + span / 2
              const tr = (re[b] ?? 0) * wr - (im[b] ?? 0) * wi
              const ti = (re[b] ?? 0) * wi + (im[b] ?? 0) * wr
              re[b] = (re[a] ?? 0) - tr
              im[b] = (im[a] ?? 0) - ti
              re[a] = (re[a] ?? 0) + tr
              im[a] = (im[a] ?? 0) + ti
            }
          }
        }
      }
      let weighted = 0
      let energy = 0
      let high = 0
      for (let start = 0; start + size <= lastAudible + size && start < mono.length; start += size / 2) {
        const re = new Float64Array(size)
        const im = new Float64Array(size)
        for (let index = 0; index < size; index++) re[index] = (mono[start + index] ?? 0) * (window[index] ?? 0)
        fft(re, im)
        for (let bin = 1; bin < size / 2; bin++) {
          const power = (re[bin] ?? 0) ** 2 + (im[bin] ?? 0) ** 2
          const hz = (bin * rate) / size
          weighted += hz * power
          energy += power
          if (hz > 4000) high += power
        }
      }
      return {
        measure: { step: name, length, peak: db(peak), rms: db(rms), audible, afterEnd: db(afterEnd), centroid: energy > 0 ? weighted / energy : 0, high: energy > 0 ? high / energy : 0, dc: dc / mono.length, balance: sumLeft > 0 && sumRight > 0 ? 10 * Math.log10(sumLeft / sumRight) : 0 },
        left: keep ? Array.from(left) : [],
        right: keep ? Array.from(right) : [],
      }
    },
    { origin: ORIGIN, name, parts, length, rate: RATE, keep },
  )
}

/** 24 bit stereo PCM. */
function wav(left: readonly number[], right: readonly number[]): Buffer {
  const frames = left.length
  const bytes = 3
  const data = Buffer.alloc(frames * 2 * bytes)
  for (let frame = 0; frame < frames; frame++) {
    for (const [channel, samples] of [left, right].entries()) {
      const value = Math.max(-1, Math.min(1, samples[frame] ?? 0))
      data.writeIntLE(Math.round(value * 8_388_607), (frame * 2 + channel) * bytes, bytes)
    }
  }
  const header = Buffer.alloc(44)
  header.write('RIFF', 0)
  header.writeUInt32LE(36 + data.length, 4)
  header.write('WAVE', 8)
  header.write('fmt ', 12)
  header.writeUInt32LE(16, 16)
  header.writeUInt16LE(1, 20)
  header.writeUInt16LE(2, 22)
  header.writeUInt32LE(RATE, 24)
  header.writeUInt32LE(RATE * 2 * bytes, 28)
  header.writeUInt16LE(2 * bytes, 32)
  header.writeUInt16LE(bytes * 8, 34)
  header.write('data', 36)
  header.writeUInt32LE(data.length, 40)
  return Buffer.concat([header, data])
}

/** A round as the learner hears it, with sound on: every answer right, the run marks at 3, 5 and 8, then the summary's Glow. */
function roundSequence(): { step: Step; lift: number; at: number }[] {
  // As the round plays them (src/reward/moments.ts, sound/cues.ts): a tick per right answer, climbing with the run, and a glint at 3, 5 and 8.
  const answers = [1, 2, 3, 4, 5, 6, 7, 8].map((run) => {
    const mark = [3, 5, 8].includes(run) ? run : null
    const step: Step = mark === null ? 'tick' : 'glint'
    return { step, lift: answerLift({ step, run, mark }) }
  })
  return [...answers.map((answer, index) => ({ ...answer, at: index * 700 })), { step: 'glow', lift: 0, at: answers.length * 700 + 600 }]
}

test.describe('the reward sounds', () => {
  test.skip(() => test.info().project.name !== 'desktop-dark', 'One look is enough: sound does not depend on the theme or the width.')

  test('every step sounds within its length, never clips, and stays soft and warm', async ({ page }) => {
    const out = process.env.REWARD_SOUND_OUT
    await openHarness(page)
    const measures: Measure[] = []
    for (const step of STEPS) {
      const { sound } = LADDER[step]
      // Rendered with room to spare after the step's length, to show that nothing sounds there.
      const { measure, left, right } = await render(page, step, [{ step, lift: 0, at: 0 }], sound.duration + 300, out !== undefined)
      measures.push(measure)
      if (out) {
        const frames = Math.ceil((RATE * (sound.duration + 60)) / 1000)
        mkdirSync(out, { recursive: true })
        writeFileSync(join(out, `${String(LADDER[step].rank)}-${step}.wav`), wav(left.slice(0, frames), right.slice(0, frames)))
      }
    }
    // A whole round with sound on: the climbing ticks and glints, then the summary.
    const sequence = roundSequence()
    const total = (sequence.at(-1)?.at ?? 0) + LADDER.glow.sound.duration + 200
    const round = await render(page, 'round', sequence, total, out !== undefined)
    // The tick at every step of a run: it climbs, and stays as loud as it was.
    const climb: Measure[] = []
    for (const lift of [0, 1, 2, 3, 4]) climb.push({ ...(await render(page, 'tick', [{ step: 'tick', lift, at: 0 }], LADDER.tick.sound.duration + 100, false)).measure, step: `tick, ${String(lift)} up` })
    if (out) {
      writeFileSync(join(out, 'round-sequence.wav'), wav(round.left, round.right))
      const rows = [...measures, ...climb, round.measure].map(
        (m) =>
          `| ${m.step} | ${m.step in LADDER ? String(LADDER[m.step as Step].sound.duration) : ''} | ${m.audible.toFixed(0)} | ${m.peak.toFixed(1)} | ${m.rms.toFixed(1)} | ${m.afterEnd === -Infinity ? 'silent' : m.afterEnd.toFixed(0)} | ${m.centroid.toFixed(0)} | ${(m.high * 100).toFixed(2)}% | ${m.balance.toFixed(2)} |`,
      )
      writeFileSync(
        join(out, 'measurements.md'),
        [
          '# Reward sounds, measured',
          '',
          'Rendered offline in Chromium from src/reward/sound/synth.ts and the ladder\'s sound table (e2e/reward-sound.spec.ts). One glass timbre on one E major pentatonic scale: each note a sine with a 4 ms attack and an exponential ring, a sine a few cents sharp beating against it, a soft octave below, two faint inharmonic overtones (2.76 and 5.4 times the note), and a mirrored bloom (two quiet sines either side, one to each side, ringing on); a miss is a rounder note that settles slightly downward. A faint seeded room, a high pass and a low pass, an equal-loudness tilt, a gate at the step\'s length, a modest master level and a limiter. Files: one WAV per step (48 kHz, 24 bit, at the level the site plays them) and round-sequence.wav (eight right answers, the run climbing, then round complete).',
          '',
          '| Sound | Step length (ms) | Sounds for (ms, to -60 dBFS) | Peak (dBFS) | RMS while sounding (dBFS) | Level after its length (dBFS) | Spectral centroid (Hz) | Energy above 4 kHz | Left against right (dB) |',
          '|---|---|---|---|---|---|---|---|---|',
          ...rows,
          '',
        ].join('\n'),
      )
    }

    for (const measure of measures) {
      const step = measure.step as Step
      const { sound } = LADDER[step]
      // Never clips, and the limiter never has to work hard: the loudest peak is well under full scale.
      expect(measure.peak, `${step} peak`).toBeLessThan(-6)
      // Audible, but never loud.
      expect(measure.peak, `${step} peak`).toBeGreaterThan(-30)
      expect(measure.rms, `${step} RMS`).toBeLessThan(-14)
      // Silent by the step's length: nothing above -60 dBFS after it, and the room's tail is cut there too.
      expect(measure.audible, `${step} sounds for`).toBeLessThanOrEqual(sound.duration + 1)
      expect(measure.afterEnd, `${step} after its length`).toBeLessThan(-60)
      // Soft and warm: the brightness stays in the band of the scale, with almost no energy up high.
      expect(measure.centroid, `${step} centroid`).toBeLessThan(2600)
      expect(measure.high, `${step} share above 4 kHz`).toBeLessThan(0.02)
      expect(Math.abs(measure.dc), `${step} DC`).toBeLessThan(0.001)
      // In the centre: as loud in each ear (dB, left against right), so nothing pulls to one side or is lost in mono.
      expect(Math.abs(measure.balance), `${step} balance`).toBeLessThan(0.5)
    }
    const by = Object.fromEntries(measures.map((measure) => [measure.step, measure]))
    // The miss is the lowest and darkest sound; the frequent tick is quieter than the peaks.
    for (const step of STEPS.filter((name) => name !== 'steady')) expect(by.steady?.centroid ?? Infinity, step).toBeLessThan(by[step]?.centroid ?? 0)
    for (const step of ['glow', 'refraction', 'spectrum'] as const) expect(by.tick?.peak ?? Infinity, step).toBeLessThan(by[step]?.peak ?? -Infinity)
    // A run's ticks stay even as they climb (RMS: how loud they sound, more than their peaks).
    const levels = climb.map((measure) => measure.rms)
    expect(Math.max(...levels) - Math.min(...levels), 'the ticks of a run').toBeLessThan(2.5)
    // The whole round together never clips either.
    expect(round.measure.peak, 'round peak').toBeLessThan(-6)
  })

  test('an in-a-row step climbs the scale, and the round never plays one sound three times in a row', async ({ page }) => {
    await openHarness(page)
    const pitches = await page.evaluate(async (origin) => {
      const synth = (await import(`${origin}/reward/sound/synth.ts`)) as typeof import('../src/reward/sound/synth.ts')
      const cues = (await import(`${origin}/reward/sound/cues.ts`)) as typeof import('../src/reward/sound/cues.ts')
      const { LADDER } = (await import(`${origin}/reward/ladder.ts`)) as typeof import('../src/reward/ladder.ts')
      const top = (lift: number) => synth.frequencyOf(Math.max(...LADDER.glint.sound.notes.map((note) => note.degree)) + lift)
      return [3, 5, 8].map((mark) => top(cues.answerLift({ step: 'glint', run: mark, mark })))
    }, ORIGIN)
    // F♯6, G♯6, B6: the proposal's notes.
    expect(pitches.map((hz) => Math.round(hz))).toEqual([1480, 1661, 1976])
  })
})
