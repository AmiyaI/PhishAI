/**
 * The reward sounds' player: recorded one-shots (bank.ts, CC0 recordings of real instruments),
 * sequenced and retuned on the Web Audio API. Each step's phrase (ladder.ts `sound`) is a list of
 * notes, each an instrument at a pitch and a time:
 *
 * - a note plays the instrument's recording nearest its pitch, retuned by its playback rate (at
 *   most a few semitones for the pitched instruments, so each still sounds like itself); a lifted
 *   phrase (a run climbing) moves up the notes of C major, one degree per step
 *   (`liftSemitones`), so every note of a run is in the key round complete resolves in;
 * - each note has its own level, an optional swell (a bowed rise instead of the strike) and a
 *   smooth fade that ends it by its length, so nothing outlasts the step and no tail stops dead;
 * - each instrument has its own tone: a low pass that is open for the strike and closes over the
 *   first milliseconds, so the brightness belongs to the strike and the ring is clear, never
 *   piercing (the glockenspiel's and the chimes' upper partials tire the ear otherwise);
 * - the phrase sounds in a small space: one stereo impulse response carries the dry notes, a short
 *   seeded room (more of it for the rarer steps) and a width in quadrature with the centre, so the
 *   tail is wide yet exactly as loud in each ear at every pitch; a gate closes over the end of the
 *   step's length, so the room never outlasts it;
 * - everything goes through one master level and a soft ceiling (an oversampled limiter that is a
 *   straight line below its knee): the sounds are mixed to stay under it, and it only ever rounds
 *   a stray peak, so nothing can clip.
 *
 * This module only builds node graphs from decoded buffers and imports nothing at run time but
 * bank.ts, so the same code that plays in the page renders offline in e2e/reward-sound.spec.ts,
 * which measures every step's loudness, peak, length, brightness and pitch and writes the WAV
 * files the owner listens to.
 */
import type { SoundCue, SoundNote } from '../ladder.ts'
import { SAMPLES, TONES, type Sample } from './bank.ts'

/** A decoded recording, and where its sound starts in it (s): a decoder's padding is skipped, the same in every browser. */
export type Recording = { readonly buffer: AudioBuffer; readonly offset: number }
/** Every recording the phrases use, by sample id (bank.ts). */
export type Recordings = ReadonlyMap<string, Recording>

/**
 * The run's scale: the notes of C major counted from D (D, E, F, G, A, B, C), in semitones above
 * D within one octave. A run starts on D and ends an octave up on D, the open ninth of C that
 * round complete then resolves, instead of landing on the tonic itself and leaving the summary
 * nothing to resolve.
 */
const RUN_SCALE = [0, 2, 3, 5, 7, 9, 10] as const

/** How far a phrase lifted `lift` degrees moves, in semitones: one degree of the run's scale per step (down for a negative lift). The phrases a run lifts start on D. */
export function liftSemitones(lift: number): number {
  const octave = Math.floor(lift / RUN_SCALE.length)
  return octave * 12 + (RUN_SCALE[lift - octave * RUN_SCALE.length] ?? 0)
}

/** A harmony note's level against the note it sits under (dB). */
const HARMONY_DB = -11
/** The whole app's level. With the ladder's gains, the rarest step peaks about 3 dB under full scale. */
export const MASTER_LEVEL = 0.9
/** The soft ceiling: linear up to this level, then rounding off towards CEILING, so nothing can clip. */
const KNEE = 0.7
const CEILING = 0.84
/** The note starts this long before its sound (s), so the strike's first millisecond is never cut. */
const PRE_ROLL = 0.0005

/** What a playing sound can do: stop at once (a skipped moment), with a fade short enough not to click. */
export type Voice = {
  /** When it is silent (context seconds). */
  readonly end: number
  stop: () => void
}

/** The app's output: one master level and the soft ceiling, then the speakers. Built once per context. */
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

/** A decoded buffer and where its sound starts: the first sample within 40 dB of its peak, less a fraction of a millisecond. */
export function recording(buffer: AudioBuffer): Recording {
  let peak = 0
  const channels = Array.from({ length: buffer.numberOfChannels }, (_, index) => buffer.getChannelData(index))
  for (const data of channels) for (const value of data) peak = Math.max(peak, Math.abs(value))
  const threshold = peak * 0.01
  let first = buffer.length
  for (const data of channels) {
    const index = data.findIndex((value) => Math.abs(value) > threshold)
    if (index >= 0) first = Math.min(first, index)
  }
  if (first === buffer.length) first = 0
  return { buffer, offset: Math.max(0, first / buffer.sampleRate - PRE_ROLL) }
}

/** The recording a note plays and how far it is retuned (a playback rate): the instrument's sample nearest in pitch. */
export function zoneOf(instrument: SoundNote['instrument'], pitch: number): { sample: Sample; rate: number } {
  let best: Sample | null = null
  for (const sample of SAMPLES) {
    if (sample.instrument !== instrument) continue
    if (!best || Math.abs(pitch - sample.pitch) < Math.abs(pitch - best.pitch)) best = sample
  }
  if (!best) throw new Error(`No recording for ${instrument}.`)
  return { sample: best, rate: 2 ** ((pitch - best.pitch) / 12) }
}

/** A fade from 1 to 0 shaped as a raised cosine: smooth at both ends, so a note never clicks as it stops. */
function fadeCurve(level: number): Float32Array<ArrayBuffer> {
  const size = 64
  return Float32Array.from({ length: size }, (_, index) => level * 0.5 * (1 + Math.cos((Math.PI * index) / (size - 1))))
}

/** The notes a phrase plays, at their pitches for this lift, with a run mark's harmony under its last note. */
export function notesOf(cue: SoundCue, lift: number, harmony: readonly number[]): { note: SoundNote; pitch: number; level: number }[] {
  const shift = (note: SoundNote) => (note.fixed ? 0 : liftSemitones(lift))
  const notes = cue.notes.map((note) => ({ note, pitch: note.pitch + shift(note), level: note.level }))
  const last = [...cue.notes].reverse().find((note) => !note.fixed)
  if (last) for (const below of harmony) notes.push({ note: { ...last, at: last.at + 4 }, pitch: last.pitch + shift(last) + below, level: last.level + HARMONY_DB })
  return notes
}

/** Notes that start within this many ms of a strike's first note are part of it (a chord, lightly strummed). */
export const STRIKE_MS = 30

/** A phrase's top line: the highest note of each strike, in order (the chimes, which stay where they are, aside). */
export function topLine(cue: SoundCue): number[] {
  const line: { at: number; pitch: number }[] = []
  for (const note of cue.notes) {
    if (note.fixed) continue
    const strike = line.at(-1)
    if (strike && note.at - strike.at <= STRIKE_MS) strike.pitch = Math.max(strike.pitch, note.pitch)
    else line.push({ at: note.at, pitch: note.pitch })
  }
  return line.map((strike) => strike.pitch)
}

/** A seeded pseudo-random source (mulberry32): the room is the same every time. */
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

/** Rooms made once per context, by length and share. */
const rooms = new WeakMap<BaseAudioContext, Map<string, AudioBuffer>>()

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
  let made = rooms.get(context)
  if (!made) {
    made = new Map()
    rooms.set(context, made)
  }
  const key = `${String(length)}:${String(space)}`
  const existing = made.get(key)
  if (existing) return existing
  const rate = context.sampleRate
  const delay = Math.round(rate * PRE_DELAY)
  const frames = 2 * HALF + 1 + delay + Math.max(1, Math.round(rate * length))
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
  // Scaled so that, across the notes' band, the room adds `space` of the note's level: its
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
  const centre = new Float32Array(frames)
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
  made.set(key, buffer)
  return buffer
}

/**
 * Plays one step's sound into `chain` at `when` (context seconds), `lift` degrees up (a run
 * climbing, `climb` dB louder each step), with `harmony` (semitones, below the phrase's last note)
 * for a run mark. Silent by the cue's duration: every note fades out by its own length, and a gate
 * closes the room over the last part of it.
 */
export function playCue(context: BaseAudioContext, chain: Chain, recordings: Recordings, cue: SoundCue, { when, lift = 0, harmony = [] }: { when: number; lift?: number; harmony?: readonly number[] }): Voice {
  // The space delays the sound by HALF samples and the ceiling's oversampling by a few more: the gate closes by the step's length regardless.
  const end = when + cue.duration / 1000 - 0.002
  // The notes (one channel) → the space (the dry notes, the room and the width) → the gate → the app's master and ceiling.
  const phrase = context.createGain()
  phrase.channelCount = 1
  phrase.channelCountMode = 'explicit'
  phrase.gain.value = 10 ** ((cue.gain + cue.climb * Math.max(0, lift)) / 20)
  const space = context.createConvolver()
  space.normalize = false
  space.buffer = spaceImpulse(context, cue.room / 1000, cue.space)
  const gate = context.createGain()
  // A long, gentle close (up to a quarter of a second for the rare steps), so a tail never stops dead.
  const close = Math.min(0.25, (cue.duration / 1000) * 0.18)
  gate.gain.setValueAtTime(1, when)
  gate.gain.setValueAtTime(1, end - close)
  gate.gain.linearRampToValueAtTime(0, end)
  phrase.connect(space)
  space.connect(gate)
  gate.connect(chain.input)

  const sources: AudioBufferSourceNode[] = []
  for (const { note, pitch, level } of notesOf(cue, lift, harmony)) {
    const { sample, rate } = zoneOf(note.instrument, pitch)
    const take = recordings.get(sample.id)
    if (!take) continue
    const start = when + note.at / 1000
    const stopAt = Math.min(end, start + note.length / 1000)
    const fade = Math.min(note.fade, note.length) / 1000
    const source = context.createBufferSource()
    source.buffer = take.buffer
    source.playbackRate.value = rate
    const tone = TONES[note.instrument]
    // Open for the strike, closing to the ring's tone (a struck bar's upper partials die first):
    // one low pass for 12 dB an octave, two in a row (a Butterworth pair) for 24.
    const stages = (tone.poles === 4 ? [0.541, 1.307] : [0.707]).map((q) => {
      const filter = context.createBiquadFilter()
      filter.type = 'lowpass'
      // A low pass's Q is in dB in the Web Audio API.
      filter.Q.value = 20 * Math.log10(q)
      filter.frequency.setValueAtTime(tone.open, start)
      filter.frequency.setTargetAtTime(tone.ring, start + tone.hold / 1000, tone.close / 1000)
      return filter
    })
    const envelope = context.createGain()
    // A recording played faster rings for less time, and slower for longer: its level is set by
    // the rate (10 log10 of it, equal energy), so a retuned note is as loud as the note it was
    // recorded at, and a run's loudness follows only its `climb`.
    const gain = 10 ** ((level + sample.gain + 10 * Math.log10(rate)) / 20)
    const rise = Math.max(tone.attack / 1000, (note.swell ?? 0) / 1000)
    envelope.gain.setValueAtTime(0, start)
    envelope.gain.linearRampToValueAtTime(gain, start + rise)
    // The fade starts after the rise's last event (two events at one time would overlap the curve).
    const fadeFrom = Math.max(start + rise + 0.001, stopAt - fade)
    envelope.gain.setValueCurveAtTime(fadeCurve(gain), fadeFrom, Math.max(0.001, stopAt - fadeFrom))
    let tail: AudioNode = source
    for (const stage of stages) {
      tail.connect(stage)
      tail = stage
    }
    tail.connect(envelope)
    envelope.connect(phrase)
    source.start(start, take.offset)
    source.stop(stopAt + 0.002)
    sources.push(source)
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
