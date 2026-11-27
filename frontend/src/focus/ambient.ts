/**
 * The focus sounds, synthesised in the page with the Web Audio API: no audio files, no network,
 * nothing for the Content-Security-Policy to allow. Three beds:
 *
 * - Brown noise: white noise through a one pole low pass, so it falls 6 dB an octave above 120 Hz.
 * - Pink noise: white noise through a three pole filter that falls 3 dB an octave (Julius O.
 *   Smith's fit, flat to about a decibel from 10 Hz to 20 kHz).
 * - Soft rain: a band of hiss, strongest between 500 Hz and 3 kHz, that breathes slowly, under quiet droplets scattered at random in
 *   pitch, place and loudness.
 *
 * Loaded only once a learner turns focus sound on (focusSound.ts), so the first load never
 * carries it. Everything is built on a BaseAudioContext, so e2e/focus-sound.spec.ts renders the
 * same graph offline in a real browser and measures it (loudness, true peak, spectral slope).
 *
 * Levels are safe by construction and by measurement. Each bed is trimmed to the same loudness,
 * the volume control is a square law (a half way slider is 12 dB down), and the loudest setting
 * stays well under the reward sounds. A compressor after the mix is a safety net only, and the
 * measurements show it does not act at any setting.
 */
import type { SoundKind } from './storage.ts'

/** Time constants of the fades (s): in reaches 95% in 1.5 s, out falls 52 dB in 1.5 s. */
export const FADE_IN = 0.5
export const FADE_OUT = 0.25
/** How long a faded out bed is kept before it is torn down (s). */
export const RETIRE_AFTER = FADE_OUT * 6

/** The volume control (0 to 100) as a linear gain: a square law, so a quiet setting is quiet, and 0 is silent. */
export function volumeGain(volume: number): number {
  const share = Math.min(100, Math.max(0, volume)) / 100
  return share * share
}

/** A seeded pseudo random source (mulberry32): a render is the same every time. */
export function seeded(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let value = state
    value = Math.imul(value ^ (value >>> 15), value | 1)
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61)
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

/**
 * Each bed's level before the volume control, as a linear gain, so all three sound equally loud
 * at the same setting (e2e/focus-sound.spec.ts holds them within 1 LU of each other, and the
 * loudest setting to its ceiling).
 */
export const TRIM: Readonly<Record<SoundKind, number>> = { brown: 0.44, pink: 0.35, rain: 0.9 }

const NOISE_SECONDS = 8

function noiseBuffer(context: BaseAudioContext, seed: number): AudioBuffer {
  const length = Math.round(context.sampleRate * NOISE_SECONDS)
  const buffer = context.createBuffer(2, length, context.sampleRate)
  for (let channel = 0; channel < 2; channel++) {
    const random = seeded(seed * 2 + channel)
    const data = buffer.getChannelData(channel)
    for (let index = 0; index < length; index++) data[index] = random() * 2 - 1
  }
  return buffer
}

function loopingNoise(context: BaseAudioContext, buffer: AudioBuffer, offset: number): AudioBufferSourceNode {
  const source = context.createBufferSource()
  source.buffer = buffer
  source.loop = true
  source.loopStart = 0
  source.loopEnd = buffer.duration
  // Start somewhere in the loop, so two beds never begin on the same samples.
  source.start(0, offset % buffer.duration)
  return source
}

/** A one pole low pass: gain 1 below `cutoff`, falling 6 dB an octave above it. */
function onePole(context: BaseAudioContext, cutoff: number): IIRFilterNode {
  const pole = Math.exp((-2 * Math.PI * cutoff) / context.sampleRate)
  return context.createIIRFilter([1 - pole], [1, -pole])
}

/** White noise to pink: falls 3 dB an octave (the 1/f fit from Julius O. Smith's notes). */
function pinkFilter(context: BaseAudioContext): IIRFilterNode {
  return context.createIIRFilter([0.049922035, -0.095993537, 0.050612699, -0.004408786], [1, -2.494956002, 2.017265875, -0.5221894])
}

function biquad(context: BaseAudioContext, type: BiquadFilterType, frequency: number, q = Math.SQRT1_2): BiquadFilterNode {
  const filter = context.createBiquadFilter()
  filter.type = type
  filter.frequency.value = frequency
  filter.Q.value = q
  return filter
}

export type Bed = {
  /** Where the bed's sound comes out, at its trimmed level. */
  readonly output: GainNode
  /** Schedules the droplets that fall before `until` (context time); beds without droplets do nothing. */
  schedule: (until: number) => void
  /** Stops every source at `when` (context time). */
  stop: (when: number) => void
}

export function createBed(context: BaseAudioContext, kind: SoundKind, seed = 1): Bed {
  const noise = noiseBuffer(context, seed)
  const random = seeded(seed + 1000)
  const output = context.createGain()
  output.gain.value = TRIM[kind]
  const sources: AudioScheduledSourceNode[] = []
  const hold = (source: AudioScheduledSourceNode) => {
    sources.push(source)
    return source
  }

  if (kind === 'brown') {
    hold(loopingNoise(context, noise, 0.3)).connect(onePole(context, 120)).connect(biquad(context, 'highpass', 25)).connect(output)
  } else if (kind === 'pink') {
    hold(loopingNoise(context, noise, 1.7)).connect(pinkFilter(context)).connect(biquad(context, 'highpass', 25)).connect(output)
  } else {
    // The hiss: a broad band of rain on a roof, breathing a little (two slow waves, a decibel or two).
    const hiss = context.createGain()
    hiss.gain.value = 0.5
    hold(loopingNoise(context, noise, 2.9)).connect(pinkFilter(context)).connect(biquad(context, 'highpass', 500)).connect(biquad(context, 'lowpass', 3200)).connect(hiss).connect(output)
    for (const [rate, depth] of [
      [0.11, 0.06],
      [0.29, 0.04],
    ] as const) {
      const wave = hold(context.createOscillator()) as OscillatorNode
      wave.frequency.value = rate
      const swing = context.createGain()
      swing.gain.value = depth
      wave.connect(swing).connect(hiss.gain)
      wave.start(0)
    }
    // The low patter under it: soft, warm noise.
    const patter = context.createGain()
    patter.gain.value = 0.25
    hold(loopingNoise(context, noise, 4.1)).connect(pinkFilter(context)).connect(biquad(context, 'lowpass', 900)).connect(patter).connect(output)
  }

  let nextDrop = 0
  const schedule = (until: number) => {
    if (kind !== 'rain') return
    if (nextDrop === 0) nextDrop = context.currentTime
    while (nextDrop < until) {
      const at = Math.max(nextDrop, context.currentTime)
      const length = 0.014 + random() * 0.03
      const voice = context.createBufferSource()
      voice.buffer = noise
      const band = biquad(context, 'bandpass', 1500 + random() * 3000, 2.5)
      const envelope = context.createGain()
      const peak = 0.04 + random() * 0.1
      envelope.gain.setValueAtTime(0.0001, at)
      envelope.gain.linearRampToValueAtTime(peak, at + 0.001)
      envelope.gain.exponentialRampToValueAtTime(0.0001, at + length)
      const pan = context.createStereoPanner()
      pan.pan.value = random() * 1.2 - 0.6
      voice.connect(band).connect(envelope).connect(pan).connect(output)
      voice.start(at, random() * (NOISE_SECONDS - 1), length + 0.01)
      voice.onended = () => {
        voice.disconnect()
        pan.disconnect()
      }
      // About eleven a second, never evenly spaced.
      nextDrop += -Math.log(1 - random()) * 0.09
    }
  }

  return { output, schedule, stop: (when) => {
      for (const source of sources) source.stop(when)
    },
  }
}

/**
 * The output stage: a gain for the volume control, then a compressor that only ever acts on a
 * stray peak (its threshold is far above any setting), then `destination` (the speakers; a test
 * listens there instead).
 */
export function createOutput(context: BaseAudioContext, volume: number, destination: AudioNode = context.destination): { input: GainNode; master: GainNode } {
  const master = context.createGain()
  master.gain.value = volumeGain(volume)
  const safety = context.createDynamicsCompressor()
  safety.threshold.value = -9
  safety.knee.value = 0
  safety.ratio.value = 20
  safety.attack.value = 0.003
  safety.release.value = 0.25
  master.connect(safety).connect(destination)
  return { input: master, master }
}

export type Player = {
  /** Fades the bed in (or back in, if it was fading out). Switching kind crossfades. */
  start: (kind: SoundKind, volume: number) => void
  setVolume: (volume: number) => void
  /** Fades out and tears the bed down. */
  stop: () => void
  /** Silences everything now. */
  dispose: () => void
  playing: () => boolean
}

type Active = { kind: SoundKind; bed: Bed; fade: GainNode; scheduler: ReturnType<typeof setInterval>; retire: ReturnType<typeof setTimeout> | null }

/** Plays the beds on a running AudioContext the page made inside a press (focusSound.ts). */
export function createPlayer(context: AudioContext, destination: AudioNode = context.destination): Player {
  let output: ReturnType<typeof createOutput> | null = null
  let current: Active | null = null
  const everything = new Set<Active>()

  const teardown = (active: Active) => {
    clearInterval(active.scheduler)
    if (active.retire !== null) clearTimeout(active.retire)
    try {
      active.bed.stop(context.currentTime)
    } catch {
      // Already stopped.
    }
    active.fade.disconnect()
    everything.delete(active)
  }

  const fadeTo = (active: Active, level: number, time: number) => {
    const now = context.currentTime
    active.fade.gain.cancelScheduledValues(now)
    active.fade.gain.setValueAtTime(active.fade.gain.value, now)
    active.fade.gain.setTargetAtTime(level, now, time)
  }

  const retire = (active: Active) => {
    if (active.retire !== null) return
    fadeTo(active, 0, FADE_OUT)
    active.retire = setTimeout(() => {
      teardown(active)
    }, RETIRE_AFTER * 1000)
  }

  return {
    start: (kind, volume) => {
      output ??= createOutput(context, volume, destination)
      output.master.gain.setTargetAtTime(volumeGain(volume), context.currentTime, 0.05)
      if (current?.kind === kind && current.retire !== null) {
        // Back before it was gone: it fades back in where it was.
        clearTimeout(current.retire)
        current.retire = null
        fadeTo(current, 1, FADE_IN)
        return
      }
      if (current?.kind === kind) return
      if (current) retire(current)
      const bed = createBed(context, kind, Math.floor(Math.random() * 1_000_000) + 1)
      const fade = context.createGain()
      fade.gain.value = 0
      bed.output.connect(fade).connect(output.input)
      bed.schedule(context.currentTime + 0.75)
      const active: Active = { kind, bed, fade, scheduler: setInterval(() => { bed.schedule(context.currentTime + 0.75); }, 250), retire: null }
      everything.add(active)
      current = active
      fadeTo(active, 1, FADE_IN)
    },
    setVolume: (volume) => {
      output?.master.gain.setTargetAtTime(volumeGain(volume), context.currentTime, 0.05)
    },
    stop: () => {
      if (current) retire(current)
      current = null
    },
    dispose: () => {
      for (const active of [...everything]) teardown(active)
      current = null
      output?.master.disconnect()
      output = null
    },
    playing: () => current !== null && current.retire === null,
  }
}
