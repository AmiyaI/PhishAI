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
import { answerHarmony, answerLift } from '../src/reward/sound/cues.ts'

/** A made up origin the page loads the sound modules from, as plain JavaScript stripped of their types. */
const ORIGIN = 'http://sound.test'
const SRC = new URL('../src/', import.meta.url).pathname
/** The modules the offline render needs; each imports only types from the others, or one of these. */
const MODULES = new Set(['reward/ladder.ts', 'reward/sound/synth.ts', 'reward/sound/cues.ts'])
const RATE = 48_000

type Measure = {
  step: string
  length: number
  /** Sample peak and true peak (4 times oversampled), dBFS. */
  peak: number
  truePeak: number
  /** Integrated loudness (ITU-R BS.1770-4: K weighted, 400 ms blocks, gated), LUFS; and the loudest 400 ms (momentary maximum). */
  loudness: number
  momentary: number
  /** How long it sounds (ms, to -60 dBFS); the level after its step's length (dBFS). */
  audible: number
  afterEnd: number
  /** The first strike's attack (ms, from 10% to 90% of its own peak), and how long from the loudest moment to 30 dB below it (ms). */
  attack: number
  decay: number
  /** Spectral centroid (Hz): overall, in the first 40 ms (the strike) and after (the ring). */
  centroid: number
  centroidStrike: number
  centroidRing: number
  /** Shares of energy: above 4 kHz in all, above 4 kHz after the first 30 ms (the sustained part), above 8 kHz in all. */
  high: number
  highSustained: number
  air: number
  dc: number
  balance: number
}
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
 * it: `name` only names it. The measures are taken in the page, where the samples are.
 */
type Part = { step: Step; lift: number; at: number; harmony?: readonly number[] }

function render(page: Page, name: string, parts: Part[], length: number, keep: boolean): Promise<Rendered> {
  return page.evaluate(
    async ({ origin, name, parts, length, rate, keep }) => {
      const synth = (await import(`${origin}/reward/sound/synth.ts`)) as typeof import('../src/reward/sound/synth.ts')
      const { LADDER } = (await import(`${origin}/reward/ladder.ts`)) as typeof import('../src/reward/ladder.ts')
      // A short lead-in, cut off before anything is measured, so the first strike is never at frame 0.
      const lead = 0.05
      const leadFrames = Math.round(lead * rate)
      // At least 400 ms, one loudness block, however short the sound.
      const frames = Math.max(Math.ceil((rate * length) / 1000), Math.ceil(rate * 0.4))
      const context = new OfflineAudioContext({ numberOfChannels: 2, length: leadFrames + frames, sampleRate: rate })
      const chain = synth.createChain(context)
      for (const part of parts) synth.playCue(context, chain, LADDER[part.step].sound, { when: lead + part.at / 1000, lift: part.lift, harmony: part.harmony ?? [] })
      const buffer = await context.startRendering()
      const left = buffer.getChannelData(0).slice(leadFrames)
      const right = buffer.getChannelData(1).slice(leadFrames)
      const db = (value: number) => (value > 0 ? 20 * Math.log10(value) : -Infinity)
      const count = left.length
      let peak = 0
      let sumLeft = 0
      let sumRight = 0
      let dc = 0
      let lastAudible = 0
      let firstAudible = -1
      const silence = 10 ** (-60 / 20)
      const mono = new Float32Array(count)
      for (let index = 0; index < count; index++) {
        const a = left[index] ?? 0
        const b = right[index] ?? 0
        mono[index] = (a + b) / 2
        peak = Math.max(peak, Math.abs(a), Math.abs(b))
        sumLeft += a * a
        sumRight += b * b
        dc += mono[index] ?? 0
        if (Math.abs(a) > silence || Math.abs(b) > silence) {
          lastAudible = index
          if (firstAudible < 0) firstAudible = index
        }
      }
      const onset = Math.max(0, firstAudible)
      const audible = ((lastAudible + 1) / rate) * 1000
      const last = parts.reduce((end, part) => Math.max(end, part.at + LADDER[part.step].sound.duration), 0)
      let afterEnd = 0
      for (let index = Math.ceil((last / 1000) * rate); index < count; index++) afterEnd = Math.max(afterEnd, Math.abs(left[index] ?? 0), Math.abs(right[index] ?? 0))

      // True peak: each channel upsampled four times with a windowed sinc (ITU-R BS.1770-4, annex 2).
      const taps = 24
      const phases = [0.25, 0.5, 0.75].map((fraction) =>
        Array.from({ length: 2 * taps }, (_, k) => {
          const x = k - taps + 1 - fraction
          const sinc = x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x)
          const hann = 0.5 + 0.5 * Math.cos((Math.PI * x) / taps)
          return sinc * hann
        }),
      )
      let truePeak = peak
      for (const channel of [left, right]) {
        for (let index = taps; index < count - taps; index++) {
          if (Math.abs(channel[index] ?? 0) < peak * 0.5) continue
          for (const kernel of phases) {
            let value = 0
            for (let k = 0; k < kernel.length; k++) value += (channel[index - taps + 1 + k] ?? 0) * (kernel[k] ?? 0)
            truePeak = Math.max(truePeak, Math.abs(value))
          }
        }
      }

      // Loudness: K weighting (the 48 kHz coefficients of BS.1770-4), then mean square per 400 ms block, 75% overlap.
      const kWeight = (input: Float32Array) => {
        const stages = [
          { b: [1.53512485958697, -2.69169618940638, 1.19839281085285], a: [-1.69065929318241, 0.73248077421585] },
          { b: [1, -2, 1], a: [-1.99004745483398, 0.99007225036621] },
        ]
        let signal = input
        for (const { b, a } of stages) {
          const out = new Float32Array(signal.length)
          let x1 = 0
          let x2 = 0
          let y1 = 0
          let y2 = 0
          for (let index = 0; index < signal.length; index++) {
            const x = signal[index] ?? 0
            const y = (b[0] ?? 0) * x + (b[1] ?? 0) * x1 + (b[2] ?? 0) * x2 - (a[0] ?? 0) * y1 - (a[1] ?? 0) * y2
            out[index] = y
            x2 = x1
            x1 = x
            y2 = y1
            y1 = y
          }
          signal = out
        }
        return signal
      }
      const weighted = [kWeight(left), kWeight(right)]
      const block = Math.round(rate * 0.4)
      const blockLoudness = (start: number) => {
        let sum = 0
        for (const channel of weighted) for (let index = start; index < start + block; index++) sum += (channel[index] ?? 0) ** 2
        return -0.691 + 10 * Math.log10(sum / block)
      }
      const blocks: number[] = []
      for (let start = 0; start + block <= count; start += block / 4) blocks.push(blockLoudness(start))
      const mean = (values: number[]) => -0.691 + 10 * Math.log10(values.reduce((total, value) => total + 10 ** ((value + 0.691) / 10), 0) / Math.max(1, values.length))
      const absolute = blocks.filter((value) => value > -70)
      const relative = mean(absolute) - 10
      const loudness = mean(absolute.filter((value) => value > relative))
      let momentary = -Infinity
      for (let start = 0; start + block <= count; start += Math.round(rate * 0.01)) momentary = Math.max(momentary, blockLoudness(start))

      // The envelope in 1 ms frames: the first strike's attack, and the decay from the loudest moment.
      const hop = Math.round(rate / 1000)
      const envelope: number[] = []
      for (let start = 0; start < count; start += hop) {
        let value = 0
        for (let index = start; index < Math.min(count, start + hop); index++) value = Math.max(value, Math.abs(mono[index] ?? 0))
        envelope.push(value)
      }
      // The first strike's own peak: the first frame after the onset where the envelope stops rising (a later note of a chord is a later peak).
      const first = Math.floor(onset / hop)
      let crest = first
      while (crest + 1 < envelope.length && (envelope[crest + 1] ?? 0) >= (envelope[crest] ?? 0)) crest++
      const strikePeak = envelope[crest] ?? 0
      const rise10 = envelope.findIndex((value, index) => index >= first && value >= strikePeak * 0.1)
      const rise90 = envelope.findIndex((value, index) => index >= first && value >= strikePeak * 0.9)
      const attack = Math.max(0, rise90 - rise10)
      const loudest = envelope.indexOf(Math.max(...envelope))
      const floor = (envelope[loudest] ?? 0) * 10 ** (-30 / 20)
      const below = envelope.findIndex((value, index) => index > loudest && value < floor)
      const decay = below < 0 ? envelope.length - loudest : below - loudest

      // Brightness, from Hann windowed frames: the centroid, and the shares of high energy, in the strike and in the ring.
      const fft = (re: Float64Array, im: Float64Array) => {
        const size = re.length
        for (let i = 1, j = 0; i < size; i++) {
          let bit = size >> 1
          for (; j & bit; bit >>= 1) j ^= bit
          j ^= bit
          if (i < j) {
            ;[re[i], re[j]] = [re[j] ?? 0, re[i] ?? 0]
            ;[im[i], im[j]] = [im[j] ?? 0, im[i] ?? 0]
          }
        }
        for (let span = 2; span <= size; span <<= 1) {
          const angle = (-2 * Math.PI) / span
          for (let start = 0; start < size; start += span) {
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
      const size = 512
      const window = Float32Array.from({ length: size }, (_, index) => 0.5 - 0.5 * Math.cos((2 * Math.PI * index) / (size - 1)))
      const totals = { all: { weighted: 0, energy: 0, high: 0, air: 0 }, strike: { weighted: 0, energy: 0 }, ring: { weighted: 0, energy: 0, high: 0 } }
      const strikeEnd = onset + Math.round(rate * 0.04)
      const sustainFrom = onset + Math.round(rate * 0.03)
      for (let start = 0; start < lastAudible && start + size <= count; start += size / 4) {
        const re = new Float64Array(size)
        const im = new Float64Array(size)
        for (let index = 0; index < size; index++) re[index] = (mono[start + index] ?? 0) * (window[index] ?? 0)
        fft(re, im)
        const centre = start + size / 2
        for (let bin = 1; bin < size / 2; bin++) {
          const power = (re[bin] ?? 0) ** 2 + (im[bin] ?? 0) ** 2
          const hz = (bin * rate) / size
          totals.all.weighted += hz * power
          totals.all.energy += power
          if (hz > 4000) totals.all.high += power
          if (hz > 8000) totals.all.air += power
          const part = centre < strikeEnd ? totals.strike : totals.ring
          part.weighted += hz * power
          part.energy += power
          if (centre >= sustainFrom && hz > 4000) totals.ring.high += power
        }
      }
      // The sustained part's high share is taken against the energy after the first 30 ms.
      let sustainedEnergy = 0
      for (let start = 0; start < lastAudible && start + size <= count; start += size / 4) {
        if (start + size / 2 < sustainFrom) continue
        const re = new Float64Array(size)
        const im = new Float64Array(size)
        for (let index = 0; index < size; index++) re[index] = (mono[start + index] ?? 0) * (window[index] ?? 0)
        fft(re, im)
        for (let bin = 1; bin < size / 2; bin++) sustainedEnergy += (re[bin] ?? 0) ** 2 + (im[bin] ?? 0) ** 2
      }
      const ratio = (a: number, b: number) => (b > 0 ? a / b : 0)
      return {
        measure: {
          step: name,
          length,
          peak: db(peak),
          truePeak: db(truePeak),
          loudness,
          momentary,
          audible,
          afterEnd: db(afterEnd),
          attack,
          decay,
          centroid: ratio(totals.all.weighted, totals.all.energy),
          centroidStrike: ratio(totals.strike.weighted, totals.strike.energy),
          centroidRing: ratio(totals.ring.weighted, totals.ring.energy),
          high: ratio(totals.all.high, totals.all.energy),
          highSustained: ratio(totals.ring.high, sustainedEnergy),
          air: ratio(totals.all.air, totals.all.energy),
          dc: dc / count,
          balance: sumLeft > 0 && sumRight > 0 ? 10 * Math.log10(sumLeft / sumRight) : 0,
        },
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
function roundSequence(): Part[] {
  // As the round plays them (src/reward/moments.ts, sound/cues.ts): a tick per right answer, climbing with the run, and a glint at 3, 5 and 8.
  const answers = [1, 2, 3, 4, 5, 6, 7, 8].map((run) => {
    const mark = [3, 5, 8].includes(run) ? run : null
    const step: Step = mark === null ? 'tick' : 'glint'
    return { step, lift: answerLift({ step, run, mark }), harmony: answerHarmony({ step, mark }) }
  })
  return [...answers.map((answer, index) => ({ ...answer, at: index * 800 })), { step: 'glow', lift: 0, at: answers.length * 800 + 600 }]
}

const fixed = (value: number, digits = 1) => (Number.isFinite(value) ? value.toFixed(digits) : 'silent')

function report(measures: Measure[]): string {
  const rows = measures.map(
    (m) =>
      `| ${m.step} | ${m.step in LADDER ? String(LADDER[m.step as Step].sound.duration) : ''} | ${m.audible.toFixed(0)} | ${fixed(m.loudness)} | ${fixed(m.momentary)} | ${fixed(m.truePeak)} | ${fixed(m.peak)} | ${m.attack.toFixed(0)} | ${m.decay.toFixed(0)} | ${m.centroidStrike.toFixed(0)} / ${m.centroidRing.toFixed(0)} | ${(m.high * 100).toFixed(1)}% / ${(m.highSustained * 100).toFixed(1)}% / ${(m.air * 100).toFixed(2)}% | ${m.balance.toFixed(2)} | ${fixed(m.afterEnd, 0)} |`,
  )
  return [
    '| Sound | Step length (ms) | Sounds for (ms, to -60 dBFS) | Integrated loudness (LUFS) | Loudest 400 ms (LUFS) | True peak (dBTP) | Sample peak (dBFS) | Attack (ms) | Decay to -30 dB (ms) | Centroid, strike / ring (Hz) | Energy above 4 kHz / above 4 kHz after 30 ms / above 8 kHz | Left against right (dB) | Level after its length (dBFS) |',
    '|---|---|---|---|---|---|---|---|---|---|---|---|---|',
    ...rows,
  ].join('\n')
}

/**
 * The loudness ladder: each step at least this much louder than the one below it, and at most the
 * larger figure (LU), so small stays small and rare is clearly bigger. Measured as the loudest 400
 * ms (BS.1770 momentary loudness): most of these sounds are shorter than one 400 ms block, and the
 * integrated figure of a sound shorter than its block depends on the silence around it, so the
 * table reports both and the ladder uses the one that does not.
 */
const STAIR = { least: 1.5, most: 5 } as const
/** Round complete is louder than the richest milestone of a run (8 in a row), heard just before it, by at least this much (LU). */
const PAYOFF = 2

test.describe('the reward sounds', () => {
  test.skip(() => test.info().project.name !== 'desktop-dark', 'One look is enough: sound does not depend on the theme or the width.')

  test('every step sounds within its length, climbs the loudness ladder, never clips, and is crisp without being harsh', async ({ page }) => {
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
    // The tick at every step of a run.
    const climb: Measure[] = []
    for (const lift of [0, 1, 2, 3, 4, 5, 6, 7]) climb.push({ ...(await render(page, 'tick', [{ step: 'tick', lift, at: 0 }], LADDER.tick.sound.duration + 100, false)).measure, step: `tick, ${String(lift)} up` })
    // The run marks' glints as a round plays them: each higher and richer.
    const marks: Measure[] = []
    for (const mark of [3, 5, 8]) {
      const moment = { step: 'glint' as const, run: mark, mark }
      marks.push({ ...(await render(page, 'glint', [{ step: 'glint', lift: answerLift(moment), harmony: answerHarmony(moment), at: 0 }], LADDER.glint.sound.duration + 100, false)).measure, step: `glint, ${String(mark)} in a row` })
    }
    const all = [...measures, ...climb, ...marks, round.measure]
    if (out) {
      writeFileSync(join(out, 'round-sequence.wav'), wav(round.left, round.right))
      writeFileSync(join(out, 'measurements.json'), `${JSON.stringify(all, null, 2)}\n`)
      writeFileSync(join(out, 'measurements-table.md'), `${report(all)}\n`)
    }

    /** Every check a sound must pass, for a step as the ladder holds it and for each form a round plays it in (a run's lifted ticks, the milestones' harmonies). */
    const comfortable = (measure: Measure, step: Step) => {
      const name = measure.step
      const { sound } = LADDER[step]
      // Never clips: the true peak (between the samples too) stays under -1 dBTP, and the soft ceiling keeps it there.
      expect(measure.truePeak, `${name} true peak`).toBeLessThan(-1)
      // Silent by the step's length: nothing above -60 dBFS after it, and the room's tail is cut there too.
      expect(measure.audible, `${name} sounds for`).toBeLessThanOrEqual(sound.duration + 1)
      expect(measure.afterEnd, `${name} after its length`).toBeLessThan(-60)
      expect(Math.abs(measure.dc), `${name} DC`).toBeLessThan(0.001)
      // In the centre: as loud in each ear (dB, left against right), so nothing pulls to one side or is lost in mono.
      expect(Math.abs(measure.balance), `${name} balance`).toBeLessThan(0.5)
      // Crisp but never harsh (each number is explained in docs/design-rules.md, B7):
      // - the strike is defined: a phrase that opens with a struck note reaches its first peak within 6 ms (one that opens bowed, swelling in, is soft by design);
      if ((sound.notes[0]?.swell ?? sound.swell) === 0) expect(measure.attack, `${name} attack`).toBeLessThanOrEqual(6)
      // - its brightness is only the strike's: after the first 30 ms, under 4% of the energy is above 4 kHz;
      expect(measure.highSustained, `${name} share above 4 kHz after the strike`).toBeLessThan(0.04)
      // - and in all, under 12% above 4 kHz and under 1% above 8 kHz (no hiss or sizzle);
      expect(measure.high, `${name} share above 4 kHz`).toBeLessThan(0.12)
      expect(measure.air, `${name} share above 8 kHz`).toBeLessThan(0.01)
      // - the ring stays in the band of the scale.
      expect(measure.centroidRing, `${name} centroid of the ring`).toBeLessThan(2600)
    }
    for (const measure of measures) comfortable(measure, measure.step as Step)
    // The forms a round plays: the tick at every step of a run (up to two octaves higher), and the run marks' glints with their harmonies.
    for (const measure of climb) comfortable(measure, 'tick')
    for (const measure of marks) comfortable(measure, 'glint')
    const by = Object.fromEntries(measures.map((measure) => [measure.step, measure]))
    // The miss is the lowest and darkest sound, and the quietest.
    for (const step of STEPS.filter((name) => name !== 'steady')) expect(by.steady?.centroidRing ?? Infinity, step).toBeLessThan(by[step]?.centroidRing ?? 0)
    // Small for common, big for rare: each step louder than the one below it, by a clear step.
    for (let index = 1; index < STEPS.length; index++) {
      const below = by[STEPS[index - 1] ?? 'steady']?.momentary ?? 0
      const step = STEPS[index] ?? 'steady'
      const rise = (by[step]?.momentary ?? 0) - below
      expect(rise, `${step} against the step below`).toBeGreaterThanOrEqual(STAIR.least)
      expect(rise, `${step} against the step below`).toBeLessThanOrEqual(STAIR.most)
    }
    // The rarest step peaks near -3 dBTP: loud enough to be an event, with headroom.
    expect(by.spectrum?.truePeak ?? 0, 'spectrum true peak').toBeGreaterThan(-4.5)
    // A run builds, and never gets quieter as it climbs: each tick at least as loud as the one before
    // (within 0.3 LU, the room's colour at one pitch), louder than every tick two or more below it,
    // and the climb as a whole rising by at least 0.25 LU a step (a fitted line, so no single pitch decides it).
    const levels = climb.map((measure) => measure.momentary)
    for (let index = 1; index < levels.length; index++) {
      expect((levels[index] ?? 0) - (levels[index - 1] ?? 0), `tick ${String(index)} up against the one before`).toBeGreaterThan(-0.3)
      for (let below = 0; below < index - 1; below++) expect(levels[index] ?? 0, `tick ${String(index)} up against ${String(below)} up`).toBeGreaterThan(levels[below] ?? 0)
    }
    const mean = (values: number[]) => values.reduce((total, value) => total + value, 0) / values.length
    const steps = levels.map((_, index) => index)
    const slope = steps.reduce((total, step, index) => total + (step - mean(steps)) * ((levels[index] ?? 0) - mean(levels)), 0) / steps.reduce((total, step) => total + (step - mean(steps)) ** 2, 0)
    expect(slope, 'the climb, LU a step').toBeGreaterThan(0.25)
    // The milestones step up, and round complete pays the run off: louder than its richest milestone.
    for (let index = 1; index < marks.length; index++) expect((marks[index]?.momentary ?? 0) - (marks[index - 1]?.momentary ?? 0), marks[index]?.step).toBeGreaterThan(0)
    expect((by.glow?.momentary ?? 0) - (marks.at(-1)?.momentary ?? 0), 'round complete against 8 in a row').toBeGreaterThanOrEqual(PAYOFF)
    // The whole round together never clips either.
    expect(round.measure.truePeak, 'round true peak').toBeLessThan(-1)
  })

  test('an in-a-row step climbs the scale, and the round never plays one sound three times in a row', async ({ page }) => {
    await openHarness(page)
    const pitches = await page.evaluate(async (origin) => {
      const synth = (await import(`${origin}/reward/sound/synth.ts`)) as typeof import('../src/reward/sound/synth.ts')
      const cues = (await import(`${origin}/reward/sound/cues.ts`)) as typeof import('../src/reward/sound/cues.ts')
      const { LADDER } = (await import(`${origin}/reward/ladder.ts`)) as typeof import('../src/reward/ladder.ts')
      // The note a glint lands on: its loudest (the run's note; the light above it is quieter).
      const landing = LADDER.glint.sound.notes.reduce((loudest, note) => (note.level > loudest.level ? note : loudest))
      const top = (lift: number) => synth.frequencyOf(landing.degree + lift)
      return [3, 5, 8].map((mark) => top(cues.answerLift({ step: 'glint', run: mark, mark })))
    }, ORIGIN)
    // B4, E5, B5: each mark lands on the run's own note (sound/cues.ts).
    expect(pitches.map((hz) => Math.round(hz))).toEqual([494, 659, 988])
  })
})
