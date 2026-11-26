/**
 * The reward sounds, synthesised in the page with the Web Audio API: no audio files, so nothing
 * to host or license and no change to the site's Content-Security-Policy. Every step's phrase
 * (ladder.ts `sound`) is drawn from one instrument, struck glass, built the way a struck object
 * sounds (modal synthesis):
 *
 * - the strike: a millisecond or two of bright, band-passed noise (the mallet meeting the glass),
 *   so every note starts with a defined, crisp edge that is gone within about 10 ms;
 * - the modes: the glass's own partials, inharmonic as a glass bowl's are (1, 2.32, 4.25, 6.63,
 *   9.38 times the note), each a little quieter and much shorter than the one below it, so a note
 *   opens bright and settles into its clear fundamental; each mode a close pair (a doublet, a
 *   fraction of a hertz to a few hertz apart, as in any real glass), so the ring beats gently and
 *   lives instead of standing still like an oscillator;
 * - the space: a short synthesised room (seeded noise with early reflections, darker as it
 *   decays) and a stereo width in quadrature with the centre, so the tail is wide yet exactly as
 *   loud in each ear at every pitch;
 * - a miss is the same glass damped (a felt mallet, its upper modes muted, a short ring): soft,
 *   low and kind, never a buzzer;
 * - the notes sit on one E major pentatonic scale from E3 to E6: a run climbs it one note per
 *   right answer, its milestones step onto the run's note, and the rare steps resolve onto the E
 *   major chord with a low E under it;
 * - every phrase is gated to silence by its step's length; the app's master level and an
 *   oversampled soft ceiling keep the loudest step about 3 dB under full scale, never clipping.
 *
 * This module only builds node graphs. It works on any BaseAudioContext, so the same code that
 * plays in the page renders offline in e2e/reward-sound.spec.ts, which measures every step's
 * loudness, peak, length, attack and brightness and writes the WAV files the owner listens to.
 * It imports nothing at run time, for that reason.
 */
import type { SoundCue } from '../ladder.ts'

/** E4, the scale's degree 0. */
const ROOT_HZ = 329.628
/** E major pentatonic, in semitones above the root within one octave. */
const PENTATONIC = [0, 2, 4, 7, 9] as const

/** A degree of the app's scale (0 is E4, 5 is E5, -5 is E3) in Hz. */
export function frequencyOf(degree: number): number {
  const octave = Math.floor(degree / PENTATONIC.length)
  const step = degree - octave * PENTATONIC.length
  const semitones = octave * 12 + (PENTATONIC[step] ?? 0)
  return ROOT_HZ * 2 ** (semitones / 12)
}

/** A mode of the glass: its ratio to the note, level, how much faster than the note it dies away, and how far apart its pair is (Hz). */
type Mode = { ratio: number; level: number; decay: number; beat: number }

type Timbre = {
  /** The modes' attack (s): a struck glass is instant, a felt mallet a little softer. */
  attack: number
  modes: readonly Mode[]
  /** The strike: its level against the note, the band its noise is centred on (Hz), its width (Q) and how fast it dies (s, a time constant). */
  strike: { level: number; band: number; q: number; fall: number }
  /** The phrase's low pass (Hz): above it, nothing. */
  lowpass: number
}

const TIMBRES: Record<SoundCue['timbre'], Timbre> = {
  glass: {
    attack: 0.0008,
    modes: [
      // A breath of body an octave below, so the glass is warm, not thin.
      { ratio: 0.5, level: 0.07, decay: 0.8, beat: 0.3 },
      { ratio: 1, level: 1, decay: 1, beat: 0.7 },
      // A sweet octave, then the glass's own inharmonic modes: quieter in the middle (no wooden bar), brighter and shorter up high (the sparkle).
      { ratio: 2, level: 0.14, decay: 0.6, beat: 1.2 },
      { ratio: 2.32, level: 0.22, decay: 0.5, beat: 1.6 },
      { ratio: 4.25, level: 0.17, decay: 0.26, beat: 2.4 },
      { ratio: 6.63, level: 0.1, decay: 0.14, beat: 3.3 },
      { ratio: 9.38, level: 0.05, decay: 0.08, beat: 4.4 },
    ],
    strike: { level: 0.34, band: 4300, q: 0.8, fall: 0.0015 },
    lowpass: 12_000,
  },
  round: {
    attack: 0.001,
    modes: [
      { ratio: 1, level: 1, decay: 1, beat: 0.6 },
      // Frosted glass: the same modes as the success sounds, a little softer up high, so it is
      // unmistakably the same glass, only touched more lightly and falling.
      { ratio: 2, level: 0.1, decay: 0.6, beat: 1.1 },
      { ratio: 2.32, level: 0.3, decay: 0.55, beat: 1.5 },
      { ratio: 4.25, level: 0.13, decay: 0.3, beat: 2.2 },
      { ratio: 6.63, level: 0.06, decay: 0.16, beat: 3 },
      { ratio: 9.38, level: 0.025, decay: 0.09, beat: 4 },
    ],
    strike: { level: 0.3, band: 4300, q: 0.8, fall: 0.0012 },
    lowpass: 9000,
  },
}

/**
 * A low note (the chords' anchor) sounds its harmonic body instead of the glass's inharmonic
 * modes, so its overtones never rub against the chord's third above it: a warm, clean root.
 */
const LOW_NOTE = 300
const BODY: readonly Mode[] = [
  { ratio: 1, level: 1, decay: 1, beat: 0.4 },
  { ratio: 2, level: 0.22, decay: 0.6, beat: 0.8 },
  { ratio: 3, level: 0.06, decay: 0.35, beat: 1.2 },
]

/**
 * The shimmer of the rare steps: quiet, high glass notes a breath apart, each answered a moment
 * later more softly, so light seems to hang above the chord. Never above B6.
 */
const SHIMMER = [
  { degree: 10, at: 0, ring: 600, level: 0.15 },
  { degree: 12, at: 80, ring: 580, level: 0.12 },
  { degree: 11, at: 170, ring: 640, level: 0.11 },
  { degree: 13, at: 270, ring: 720, level: 0.09 },
] as const
const SHIMMER_ECHO = 0.034
/** The stronger mode of each pair's share of its level: the beat's depth is twice the weaker one's. */
const PAIR = 0.72
/** A run mark's harmony notes against the note they sit under. */
const HARMONY_LEVEL = 0.36

/** No partial above this (Hz): nothing near the top of hearing. */
const PARTIAL_CEILING = 11_000
/** Above this (Hz) an overtone is quieter and shorter, the more so the higher it is. */
const HIGH_PARTIAL = 4500
/** Below this (Hz) the phrase is thinned, so a chord never turns muddy. */
const HIGHPASS = 120
/**
 * Higher notes sound louder to the ear at the same level, so each note is set a little lower the
 * higher it is (by this power of its pitch against the root), and the top of the scale never
 * turns piercing.
 */
const EQUAL_LOUDNESS = 0.18
/** The whole app's level. With the ladder's gains, the rarest step peaks about 3 dB under full scale. */
export const MASTER_LEVEL = 0.9
/** The soft ceiling: linear up to this level, then rounding off towards CEILING, so nothing can clip. */
const KNEE = 0.66
const CEILING = 0.8

/** What a playing sound can do: stop at once (a skipped moment), with a fade short enough not to click. */
export type Voice = {
  /** When it is silent (context seconds). */
  readonly end: number
  stop: () => void
}

/** The app's output: one master level and a soft ceiling, then the speakers. Built once per context. */
export type Chain = { readonly input: AudioNode }

function ceilingCurve(): Float32Array<ArrayBuffer> {
  const size = 4097
  const curve = new Float32Array(size)
  for (let index = 0; index < size; index++) {
    const x = (index / (size - 1)) * 2 - 1
    const magnitude = Math.abs(x)
    const shaped = magnitude <= KNEE ? magnitude : KNEE + (CEILING - KNEE) * Math.tanh((magnitude - KNEE) / (CEILING - KNEE))
    curve[index] = Math.sign(x) * shaped
  }
  return curve
}

export function createChain(context: BaseAudioContext): Chain {
  const master = context.createGain()
  master.gain.value = MASTER_LEVEL
  // A soft ceiling, oversampled so its rounding never folds back as aliasing. Below the knee it is
  // a straight line: the sounds are mixed to stay there, and it only ever rounds a stray peak.
  const ceiling = context.createWaveShaper()
  ceiling.curve = ceilingCurve()
  ceiling.oversample = '4x'
  master.connect(ceiling)
  ceiling.connect(context.destination)
  return { input: master }
}

/** A seeded pseudo-random source (mulberry32): the room and the strikes are the same every time. */
function seeded(seed: number): () => number {
  let state = seed >>> 0
  return () => {
    state = (state + 0x6d2b79f5) >>> 0
    let value = state
    value = Math.imul(value ^ (value >>> 15), value | 1)
    value ^= value + Math.imul(value ^ (value >>> 7), value | 61)
    return ((value ^ (value >>> 14)) >>> 0) / 4294967296
  }
}

/** Buffers made once per context: the strike's noise, and a room per length. */
const made = new WeakMap<BaseAudioContext, Map<string, AudioBuffer>>()

function cached(context: BaseAudioContext, key: string, build: () => AudioBuffer): AudioBuffer {
  let buffers = made.get(context)
  if (!buffers) {
    buffers = new Map()
    made.set(context, buffers)
  }
  let buffer = buffers.get(key)
  if (!buffer) {
    buffer = build()
    buffers.set(key, buffer)
  }
  return buffer
}

/** The strike: 40 ms of seeded white noise. */
function strikeNoise(context: BaseAudioContext): AudioBuffer {
  return cached(context, 'strike', () => {
    const buffer = context.createBuffer(1, Math.round(context.sampleRate * 0.04), context.sampleRate)
    const data = buffer.getChannelData(0)
    const random = seeded(0x7e1a)
    for (let frame = 0; frame < data.length; frame++) data[frame] = random() * 2 - 1
    return buffer
  })
}

/** The room starts this long after the note (s): it follows the strike instead of blurring it. */
const PRE_DELAY = 0.016
/** Half the length of the stereo filter (samples): the whole sound is delayed by this much (under 3 ms at 48 kHz). */
const HALF = 128
/** How wide the sound is: the side signal's level against the centre's. */
const WIDTH = 0.5

/**
 * The space around the notes, as one stereo impulse response that carries the dry sound too: the
 * centre is the note itself plus a short room (`length` seconds to about 60 dB down: a few early
 * reflections, then decaying noise, bright at first and darker as it fades) at `space` of its
 * level; the sides add and take away the same signal shifted 90 degrees in phase (a windowed
 * Hilbert filter). A side in quadrature with the centre adds nothing to either ear's level at any
 * pitch, so the sound is wide (the ears differ in phase) and exactly as loud in each ear: a pure
 * tone is never pulled to one side, which a room with a different noise in each ear does.
 */
function spaceImpulse(context: BaseAudioContext, length: number, space: number): AudioBuffer {
  return cached(context, `space:${String(length)}:${String(space)}`, () => {
    const rate = context.sampleRate
    const delay = Math.round(rate * PRE_DELAY)
    const frames = 2 * HALF + 1 + delay + Math.max(1, Math.round(rate * length))
    const centre = new Float32Array(frames)
    const random = seeded(0x51a55)
    const dark = length / 6.9
    const bright = dark * 0.55
    let smooth = 0
    const room = new Float32Array(frames)
    for (let frame = HALF + delay; frame < frames; frame++) {
      const t = (frame - HALF - delay) / rate
      const white = random() * 2 - 1
      smooth += 0.4 * (white - smooth)
      // The diffuse tail builds over its first 20 ms, so it blooms after the strike rather than blurring it.
      const onset = 1 - Math.exp(-t / 0.02)
      room[frame] = (0.6 * white * Math.exp(-t / bright) + smooth * 1.3 * Math.exp(-t / dark)) * onset
    }
    // Early reflections: a few taps in the first 30 ms, softer as they come later.
    for (let tap = 0; tap < 6; tap++) {
      const at = HALF + delay + Math.round(rate * (0.002 + random() * 0.028))
      if (at < frames) room[at] = (room[at] ?? 0) + (random() < 0.5 ? -1 : 1) * (0.9 - tap * 0.12)
    }
    // Scaled so that, across the scale's band, the room adds `space` of the note's level: its
    // response measured at pitches from 300 Hz to 3 kHz, and its average magnitude set to `space`.
    let response = 0
    const probes = 48
    for (let probe = 0; probe < probes; probe++) {
      const omega = (2 * Math.PI * 300 * 10 ** (probe / probes)) / rate
      let re = 0
      let im = 0
      for (let frame = 0; frame < frames; frame++) {
        const value = room[frame] ?? 0
        if (value === 0) continue
        re += value * Math.cos(omega * frame)
        im -= value * Math.sin(omega * frame)
      }
      response += re * re + im * im
    }
    const scale = response > 0 ? space / Math.sqrt(response / probes) : 0
    for (let frame = 0; frame < frames; frame++) centre[frame] = (room[frame] ?? 0) * scale
    centre[HALF] = (centre[HALF] ?? 0) + 1
    // The side: the centre through a Blackman windowed Hilbert filter (odd taps only), centred on HALF.
    const side = new Float32Array(frames)
    for (let offset = 1; offset <= HALF; offset += 2) {
      const blackman = 0.42 + 0.5 * Math.cos((Math.PI * offset) / HALF) + 0.08 * Math.cos((2 * Math.PI * offset) / HALF)
      const tap = (2 / (Math.PI * offset)) * blackman
      for (let frame = 0; frame < frames; frame++) {
        const value = centre[frame] ?? 0
        if (value === 0) continue
        // h[+offset] = tap, h[-offset] = -tap: the centre is already delayed by HALF, so the side lines up with it.
        if (frame + offset < frames) side[frame + offset] = (side[frame + offset] ?? 0) + tap * value
        if (frame - offset >= 0) side[frame - offset] = (side[frame - offset] ?? 0) - tap * value
      }
    }
    const buffer = context.createBuffer(2, frames, rate)
    const left = buffer.getChannelData(0)
    const right = buffer.getChannelData(1)
    for (let frame = 0; frame < frames; frame++) {
      left[frame] = (centre[frame] ?? 0) + WIDTH * (side[frame] ?? 0)
      right[frame] = (centre[frame] ?? 0) - WIDTH * (side[frame] ?? 0)
    }
    return buffer
  })
}

type Strike = { frequency: number; start: number; ring: number; level: number; swell: number; timbre: Timbre; stopAt: number; bite?: number; plain?: boolean }

/** A sine with an envelope: rises over `rise` to `peak`, then rings away with time constant `tau`. Returns its oscillator. */
function tone(context: BaseAudioContext, bus: AudioNode, { pitch, start, rise, peak, tau, stopAt }: { pitch: number; start: number; rise: number; peak: number; tau: number; stopAt: number }): OscillatorNode {
  const oscillator = context.createOscillator()
  oscillator.type = 'sine'
  oscillator.frequency.value = pitch
  const envelope = context.createGain()
  envelope.gain.setValueAtTime(0, start)
  envelope.gain.linearRampToValueAtTime(peak, start + rise)
  envelope.gain.setTargetAtTime(0, start + rise, tau)
  oscillator.connect(envelope)
  envelope.connect(bus)
  oscillator.start(start)
  oscillator.stop(stopAt)
  return oscillator
}

/** One struck (or, with `swell`, bowed) note into `bus`: its strike and its modes, each a beating pair. Returns what has to be stopped to silence it. */
function strike(context: BaseAudioContext, bus: AudioNode, note: Strike): AudioScheduledSourceNode[] {
  const { frequency, start, ring, level, swell, timbre, stopAt, bite = 1, plain = false } = note
  const sources: AudioScheduledSourceNode[] = []
  const peak = level * (ROOT_HZ / frequency) ** EQUAL_LOUDNESS
  // The fundamental rings to about 30 dB down (e^-3.45) by the end of its ring, a full tail; the gate's long fade takes the rest.
  const tau = Math.max(0.004, ring / 3.45)
  const rise = Math.max(timbre.attack, swell)

  for (const mode of frequency < LOW_NOTE ? BODY : timbre.modes) {
    const pitch = frequency * mode.ratio
    if (pitch > PARTIAL_CEILING) continue
    // A mode high up is quieter and shorter still: brightness belongs to the strike, not the ring.
    const high = pitch > HIGH_PARTIAL ? HIGH_PARTIAL / pitch : 1
    const modeLevel = peak * mode.level * high * (plain && mode.ratio > 1 ? 0.5 : 1)
    const modeTau = Math.max(0.003, tau * mode.decay * high * high)
    // The pair: two sines `beat` Hz apart, one stronger (PAIR of the level), starting in phase, so
    // they beat the same way in both ears and at every pitch, gently (a ring that breathes, never
    // one that dies away and swells back).
    for (const [side, share] of [[-0.5, PAIR], [0.5, 1 - PAIR]] as const) {
      sources.push(tone(context, bus, { pitch: pitch + side * mode.beat, start, rise, peak: modeLevel * share, tau: modeTau, stopAt }))
    }
  }

  // The strike: a millisecond or two of band-passed noise, the mallet's edge. A bowed (swelled) note has none.
  if (swell === 0 && timbre.strike.level > 0 && frequency >= LOW_NOTE) {
    const noise = context.createBufferSource()
    noise.buffer = strikeNoise(context)
    const band = context.createBiquadFilter()
    band.type = 'bandpass'
    band.frequency.value = Math.min(9000, Math.max(timbre.strike.band, frequency * 3))
    band.Q.value = timbre.strike.q
    const envelope = context.createGain()
    const amount = peak * timbre.strike.level * bite * (plain ? 0.5 : 1)
    envelope.gain.setValueAtTime(0, start)
    envelope.gain.linearRampToValueAtTime(amount, start + 0.0004)
    envelope.gain.setTargetAtTime(0, start + 0.0004, timbre.strike.fall)
    noise.connect(band)
    band.connect(envelope)
    envelope.connect(bus)
    // A different stretch of the noise for each pitch, so two strikes never sound identical.
    const offset = (Math.round(frequency) % 17) / 1000
    noise.start(start, offset, 0.02)
    sources.push(noise)
  }
  return sources
}

/**
 * Plays one step's sound into `chain` at `when` (context seconds), `lift` degrees up the scale
 * (an in-a-row step climbs it, a little louder each degree). Silent by the cue's duration,
 * whatever its room: a gate closes over the last part of it, so nothing outlasts the step.
 */
export function playCue(context: BaseAudioContext, chain: Chain, cue: SoundCue, { when, lift = 0, harmony = [] }: { when: number; lift?: number; harmony?: readonly number[] }): Voice {
  const timbre = TIMBRES[cue.timbre]
  // The space delays the sound by HALF samples and the ceiling's oversampling by a few more: the gate closes by the step's length regardless.
  const end = when + cue.duration / 1000 - 0.002
  const stopAt = end + 0.01

  // The phrase's notes (one channel) → a high pass and a low pass → the space (the dry note, its room and the stereo) → the gate → the app's master and ceiling.
  const notes = context.createGain()
  notes.channelCount = 1
  notes.channelCountMode = 'explicit'
  notes.gain.value = cue.gain * 10 ** ((cue.climb * Math.max(0, lift)) / 20)
  const body = context.createBiquadFilter()
  body.type = 'highpass'
  body.frequency.value = HIGHPASS
  body.Q.value = 0.5
  const tone = context.createBiquadFilter()
  tone.type = 'lowpass'
  tone.frequency.value = timbre.lowpass
  tone.Q.value = 0.5
  const gate = context.createGain()
  // A long, gentle close (up to a quarter of a second for the rare steps), so a tail never stops dead.
  const fade = Math.min(0.25, (cue.duration / 1000) * 0.18)
  gate.gain.setValueAtTime(1, when)
  gate.gain.setValueAtTime(1, end - fade)
  gate.gain.linearRampToValueAtTime(0, end)
  notes.connect(body)
  body.connect(tone)
  // One channel into the space, which makes the stereo (its impulse carries the dry note too).
  const space = context.createConvolver()
  space.normalize = false
  space.buffer = spaceImpulse(context, cue.room / 1000, cue.space)
  tone.connect(space)
  space.connect(gate)
  gate.connect(chain.input)

  const sources: AudioScheduledSourceNode[] = []
  for (const [order, note] of cue.notes.entries()) {
    // Played, not sequenced: each note a few milliseconds early or late and a touch softer or
    // louder, the same every time (from its place in the phrase), so a chord never sounds machine-stacked.
    const lean = ((note.degree * 7 + order * 13) % 7) - 3
    const at = when + (note.at + (note.at > 0 ? lean : 0)) / 1000
    const touch = 1 + (((note.degree * 5 + order * 3) % 5) - 2) * 0.035
    // The glint's light: the same note an octave up, quiet and plain, struck with it.
    // A higher milestone (a longer run) is a little brighter: the light grows with the run.
    if (cue.octave > 0) sources.push(...strike(context, notes, { frequency: frequencyOf(note.degree + lift) * 2, start: at, ring: (note.ring / 1000) * 0.8, level: note.level * touch * cue.octave * (1 + 0.15 * Math.max(0, lift)), swell: (note.swell ?? cue.swell) / 1000, timbre, stopAt, bite: cue.bite, plain: true }))
    sources.push(...strike(context, notes, { frequency: frequencyOf(note.degree + lift) * 2 ** ((note.semitones ?? 0) / 12), start: at, ring: note.ring / 1000, level: note.level * touch, swell: (note.swell ?? cue.swell) / 1000, timbre, stopAt, bite: cue.bite }))
  }
  // A run mark's harmony: notes under the phrase's last note, struck with it, a little softer.
  const last = cue.notes.at(-1)
  if (last) {
    for (const below of harmony) {
      sources.push(...strike(context, notes, { frequency: frequencyOf(last.degree + lift + below), start: when + last.at / 1000 + 0.006, ring: last.ring / 1000, level: last.level * HARMONY_LEVEL, swell: 0, timbre, stopAt, bite: cue.bite }))
    }
  }
  if (cue.shimmerAt !== null) {
    for (const note of SHIMMER) {
      const start = when + (cue.shimmerAt + note.at) / 1000
      const ring = Math.min(note.ring / 1000, end - start - SHIMMER_ECHO)
      if (ring <= 0) continue
      // Struck, and answered a moment later more softly: a sparkle that hangs in the space.
      for (const [answer, share] of [1, 0.55].entries()) {
        sources.push(...strike(context, notes, { frequency: frequencyOf(note.degree), start: start + answer * SHIMMER_ECHO, ring, level: note.level * share, swell: 0, timbre: TIMBRES.glass, stopAt, plain: true }))
      }
    }
  }

  let stopped = false
  return {
    end,
    stop: () => {
      if (stopped) return
      stopped = true
      const now = context.currentTime
      if (now >= end) return
      // A fade of a few milliseconds: stopping at once, without a click.
      gate.gain.cancelScheduledValues(now)
      gate.gain.setValueAtTime(gate.gain.value, now)
      gate.gain.linearRampToValueAtTime(0, now + 0.012)
      for (const source of sources) {
        try {
          source.stop(now + 0.015)
        } catch {
          // Already stopped.
        }
      }
    },
  }
}
