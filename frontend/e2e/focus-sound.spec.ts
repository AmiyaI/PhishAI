// The focus sounds rendered offline, in a real browser, from the code the site plays
// (src/focus/ambient.ts), and measured, the way e2e/reward-sound.spec.ts measures the reward
// sounds: integrated loudness (ITU-R BS.1770-4: K weighted, 400 ms blocks, gated), peak levels
// and the spectrum's slope, so a bed that is too loud, clips, or is not the noise it names fails
// here without anyone having to listen. The fades and the stop are measured live, on a real
// AudioContext. One look is enough: sound does not depend on the theme or the width.
//
// With FOCUS_SOUND_OUT=<folder>, it also writes each bed as a WAV file and a short report, for a
// person to listen to (the design references keep them, outside the repository).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

const ORIGIN = 'http://focus-sound.test'
const SRC = new URL('../src/', import.meta.url).pathname
/** The modules the render needs; ambient.ts imports only a type. */
const MODULES = new Set(['focus/ambient.ts', 'focus/fades.ts'])
const RATE = 48_000
const KINDS = ['brown', 'pink', 'rain'] as const
type Kind = (typeof KINDS)[number]

/** The loudest setting must stay under this integrated loudness (LUFS), which is also under the reward tick (-25.2 LUFS as e2e/reward-sound.spec.ts measures it), and under this sample peak (dBFS). */
const CEILING_LUFS = -25
const CEILING_PEAK = -9
/** Each bed's loudness at the top setting, within this many LU of the others: they sound equally loud. */
const EQUAL_WITHIN = 1

type Measure = { kind: string; volume: number; loudness: number; peak: number; rms: number; slope: number; low: number; mid: number; high: number }
type Rendered = { measure: Measure; left: number[]; right: number[] }

async function openHarness(page: Page) {
  await page.route(`${ORIGIN}/**`, async (route) => {
    const path = new URL(route.request().url()).pathname.slice(1)
    if (path === '') return route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>focus sound</title>' })
    if (!MODULES.has(path)) return route.fulfill({ status: 404, body: '' })
    return route.fulfill({ contentType: 'text/javascript', body: stripTypeScriptTypes(readFileSync(join(SRC, path), 'utf8')) })
  })
  await page.goto(`${ORIGIN}/`)
}

function render(page: Page, kind: Kind, volume: number, seconds: number, keep: boolean): Promise<Rendered> {
  return page.evaluate(
    async ({ origin, kind, volume, seconds, rate, keep }) => {
      const ambient = (await import(`${origin}/focus/ambient.ts`)) as typeof import('../src/focus/ambient.ts')
      const context = new OfflineAudioContext({ numberOfChannels: 2, length: rate * seconds, sampleRate: rate })
      const out = ambient.createOutput(context, volume)
      const bed = ambient.createBed(context, kind, 7)
      bed.output.connect(out.input)
      bed.schedule(seconds)
      const buffer = await context.startRendering()
      // Past the first 2 s, so the measure is of the bed, not of the filters settling.
      const skip = rate * 2
      const left = buffer.getChannelData(0).slice(skip)
      const right = buffer.getChannelData(1).slice(skip)
      const count = left.length
      const db = (value: number) => (value > 0 ? 20 * Math.log10(value) : -Infinity)
      let peak = 0
      let sum = 0
      for (let index = 0; index < count; index++) {
        peak = Math.max(peak, Math.abs(left[index] ?? 0), Math.abs(right[index] ?? 0))
        sum += (left[index] ?? 0) ** 2 + (right[index] ?? 0) ** 2
      }
      // K weighting (the 48 kHz coefficients of BS.1770-4), 400 ms blocks every 100 ms, absolute then relative gate.
      const kWeight = (input: Float32Array) => {
        let signal = input
        for (const { b, a } of [
          { b: [1.53512485958697, -2.69169618940638, 1.19839281085285], a: [-1.69065929318241, 0.73248077421585] },
          { b: [1, -2, 1], a: [-1.99004745483398, 0.99007225036621] },
        ]) {
          const result = new Float32Array(signal.length)
          let x1 = 0
          let x2 = 0
          let y1 = 0
          let y2 = 0
          for (let index = 0; index < signal.length; index++) {
            const x = signal[index] ?? 0
            const y = (b[0] ?? 0) * x + (b[1] ?? 0) * x1 + (b[2] ?? 0) * x2 - (a[0] ?? 0) * y1 - (a[1] ?? 0) * y2
            result[index] = y
            x2 = x1
            x1 = x
            y2 = y1
            y1 = y
          }
          signal = result
        }
        return signal
      }
      const weighted = [kWeight(left), kWeight(right)]
      const block = Math.round(rate * 0.4)
      const blocks: number[] = []
      for (let start = 0; start + block <= count; start += block / 4) {
        let total = 0
        for (const channel of weighted) for (let index = start; index < start + block; index++) total += (channel[index] ?? 0) ** 2
        blocks.push(-0.691 + 10 * Math.log10(total / block))
      }
      const mean = (values: number[]) => -0.691 + 10 * Math.log10(values.reduce((total, value) => total + 10 ** ((value + 0.691) / 10), 0) / Math.max(1, values.length))
      const absolute = blocks.filter((value) => value > -70)
      const loudness = absolute.length === 0 ? -Infinity : mean(absolute.filter((value) => value > mean(absolute) - 10))

      // Spectrum: averaged power in Hann windowed frames of 4096 (Welch), the mono sum.
      const size = 4096
      const re = new Float64Array(size)
      const im = new Float64Array(size)
      const power = new Float64Array(size / 2)
      const window = Float64Array.from({ length: size }, (_, index) => 0.5 - 0.5 * Math.cos((2 * Math.PI * index) / (size - 1)))
      let frames = 0
      for (let start = 0; start + size <= count; start += size * 2) {
        for (let index = 0; index < size; index++) {
          re[index] = (((left[start + index] ?? 0) + (right[start + index] ?? 0)) / 2) * (window[index] ?? 0)
          im[index] = 0
        }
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
          for (let at = 0; at < size; at += span) {
            for (let k = 0; k < span / 2; k++) {
              const wr = Math.cos(angle * k)
              const wi = Math.sin(angle * k)
              const a = at + k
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
        for (let bin = 0; bin < size / 2; bin++) power[bin] = (power[bin] ?? 0) + (re[bin] ?? 0) ** 2 + (im[bin] ?? 0) ** 2
        frames++
      }
      // Slope in dB per octave, a line fitted to the power in each third octave from 400 Hz to 6 kHz.
      const bandPower = (from: number, to: number) => {
        let total = 0
        let bins = 0
        for (let bin = 1; bin < size / 2; bin++) {
          const hz = (bin * rate) / size
          if (hz >= from && hz < to) {
            total += power[bin] ?? 0
            bins++
          }
        }
        return total / Math.max(1, bins) / Math.max(1, frames)
      }
      const points: { x: number; y: number }[] = []
      for (let centre = 400; centre < 6000; centre *= 2 ** (1 / 3)) points.push({ x: Math.log2(centre), y: 10 * Math.log10(bandPower(centre / 2 ** (1 / 6), centre * 2 ** (1 / 6))) })
      const mx = points.reduce((total, point) => total + point.x, 0) / points.length
      const my = points.reduce((total, point) => total + point.y, 0) / points.length
      const slope = points.reduce((total, point) => total + (point.x - mx) * (point.y - my), 0) / points.reduce((total, point) => total + (point.x - mx) ** 2, 0)
      const share = (from: number, to: number) => {
        let band = 0
        let all = 0
        for (let bin = 1; bin < size / 2; bin++) {
          const hz = (bin * rate) / size
          all += power[bin] ?? 0
          if (hz >= from && hz < to) band += power[bin] ?? 0
        }
        return band / all
      }
      return {
        measure: {
          kind,
          volume,
          loudness,
          peak: db(peak),
          rms: db(Math.sqrt(sum / (2 * count))),
          slope,
          low: share(0, 300),
          mid: share(300, 4000),
          high: share(4000, rate / 2),
        },
        left: keep ? Array.from(left) : [],
        right: keep ? Array.from(right) : [],
      }
    },
    { origin: ORIGIN, kind, volume, seconds, rate: RATE, keep },
  )
}

/** 16 bit stereo PCM. */
function wav(left: readonly number[], right: readonly number[]): Buffer {
  const data = Buffer.alloc(left.length * 4)
  for (let frame = 0; frame < left.length; frame++) {
    data.writeInt16LE(Math.round(Math.max(-1, Math.min(1, left[frame] ?? 0)) * 32767), frame * 4)
    data.writeInt16LE(Math.round(Math.max(-1, Math.min(1, right[frame] ?? 0)) * 32767), frame * 4 + 2)
  }
  const header = Buffer.alloc(44)
  header.write('RIFF', 0)
  header.writeUInt32LE(36 + data.length, 4)
  header.write('WAVEfmt ', 8)
  header.writeUInt32LE(16, 16)
  header.writeUInt16LE(1, 20)
  header.writeUInt16LE(2, 22)
  header.writeUInt32LE(RATE, 24)
  header.writeUInt32LE(RATE * 4, 28)
  header.writeUInt16LE(4, 32)
  header.writeUInt16LE(16, 34)
  header.write('data', 36)
  header.writeUInt32LE(data.length, 40)
  return Buffer.concat([header, data])
}

test.describe('the focus sounds', () => {
  test.skip(() => test.info().project.name !== 'desktop-dark', 'One look is enough: sound does not depend on the theme or the width.')

  test('each bed is the noise it names, equally loud, and gentle at its loudest setting', async ({ page }) => {
    test.setTimeout(180_000)
    const out = process.env.FOCUS_SOUND_OUT
    await openHarness(page)
    const loudest: Measure[] = []
    const rows: Measure[] = []
    const settings: Record<string, { top: Measure; usual: Measure; quiet: Measure }> = {}
    for (const kind of KINDS) {
      const top = await render(page, kind, 100, 12, out !== undefined)
      const usual = await render(page, kind, 50, 12, false)
      const quiet = await render(page, kind, 20, 12, false)
      loudest.push(top.measure)
      rows.push(top.measure, usual.measure, quiet.measure)
      settings[kind] = { top: top.measure, usual: usual.measure, quiet: quiet.measure }
      if (out) {
        mkdirSync(out, { recursive: true })
        writeFileSync(join(out, `${kind}-100.wav`), wav(top.left, top.right))
      }
    }
    if (out) writeFileSync(join(out, 'measurements.json'), `${JSON.stringify(rows, null, 2)}\n`)
    for (const [kind, { top, usual, quiet }] of Object.entries(settings)) {
      // Safe: the loudest setting is under the ceiling in loudness and peak.
      expect(top.loudness, `${kind} loudness at 100`).toBeLessThan(CEILING_LUFS)
      expect(top.peak, `${kind} peak at 100`).toBeLessThan(CEILING_PEAK)
      // The volume control is a square law: half way is 12 dB under the top (a small margin for the gate and the droplets), a fifth of it 28 dB.
      expect(top.loudness - usual.loudness, `${kind} 100 against 50`).toBeGreaterThan(10.5)
      expect(top.loudness - usual.loudness, `${kind} 100 against 50`).toBeLessThan(13.5)
      expect(top.loudness - quiet.loudness, `${kind} 100 against 20`).toBeGreaterThan(26)
    }
    // Equally loud at the same setting.
    const levels = loudest.map((measure) => measure.loudness)
    expect(Math.max(...levels) - Math.min(...levels), 'loudness spread between the beds').toBeLessThanOrEqual(EQUAL_WITHIN)
    const by = Object.fromEntries(loudest.map((measure) => [measure.kind, measure])) as Record<Kind, Measure>
    // Brown falls about 6 dB an octave, pink about 3, and rain is a band of hiss, not a rumble.
    expect(by.brown.slope, 'brown slope').toBeLessThan(-5)
    expect(by.brown.slope, 'brown slope').toBeGreaterThan(-7.5)
    expect(by.pink.slope, 'pink slope').toBeLessThan(-2.2)
    expect(by.pink.slope, 'pink slope').toBeGreaterThan(-3.8)
    expect(by.rain.mid, 'rain energy 300 Hz to 4 kHz').toBeGreaterThan(0.5)
    expect(by.brown.high, 'brown energy above 4 kHz').toBeLessThan(0.03)
  })

  test('fades in, follows the volume, fades out on stop and goes silent', async ({ page, browserName }) => {
    test.skip(browserName !== 'chromium', 'Audio starts here without a press; Firefox needs a real one. The fade is the same code.')
    await openHarness(page)
    const levels = await page.evaluate(async (origin) => {
      const ambient = (await import(`${origin}/focus/ambient.ts`)) as typeof import('../src/focus/ambient.ts')
      const audio = new AudioContext()
      await audio.resume()
      const tap = audio.createAnalyser()
      tap.fftSize = 2048
      const player = ambient.createPlayer(audio, tap)
      const level = () => {
        const data = new Float32Array(tap.fftSize)
        tap.getFloatTimeDomainData(data)
        return Math.sqrt(data.reduce((total, value) => total + value * value, 0) / data.length)
      }
      const wait = (seconds: number) => new Promise((resolve) => setTimeout(resolve, seconds * 1000))
      const started = audio.state
      player.start('brown', 100)
      await wait(0.15)
      const early = level()
      await wait(3.2)
      const steady = level()
      player.setVolume(50)
      await wait(0.6)
      const halved = level()
      player.stop()
      await wait(ambient.RETIRE_AFTER + 0.4)
      const silent = level()
      const playing = player.playing()
      player.dispose()
      await audio.close()
      return { started, early, steady, halved, silent, playing }
    }, ORIGIN)
    expect(levels.started).toBe('running')
    // It comes in: the first 150 ms are well under the steady level.
    expect(levels.early).toBeLessThan(levels.steady * 0.5)
    expect(levels.steady).toBeGreaterThan(0.001)
    // Half the volume is a quarter of the gain (a square law), so about 12 dB down.
    expect(levels.halved / levels.steady).toBeGreaterThan(0.15)
    expect(levels.halved / levels.steady).toBeLessThan(0.4)
    // Stopped: faded out and torn down, nothing sounds.
    expect(levels.silent).toBeLessThan(0.00005)
    expect(levels.playing).toBe(false)
  })
})
