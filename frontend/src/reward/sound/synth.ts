/**
 * The reward sounds, synthesised in the page with the Web Audio API: no audio files, so nothing
 * to host or license and no change to the site's Content-Security-Policy. Every step's phrase
 * (ladder.ts `sound`) is drawn from one timbre, glass in light:
 *
 * - each note is a sine with a quick, soft attack and an exponential ring, a second sine a few
 *   cents above it that slowly beats against it (the glass "breathes"), and two faint
 *   inharmonic overtones (2.76 and 5.4 times the note, as a struck glass bar has) that die
 *   away first;
 * - a miss is a softer, rounder note in the same glass: a sine, a quiet octave and a fainter
 *   overtone, darker, with a slower attack, so it is never a buzzer;
 * - the notes sit on one E major pentatonic scale between about 400 Hz and 2.2 kHz, so every
 *   step sounds in the same key and an in-a-row step can climb it;
 * - each note blooms after the strike: two quiet sines either side of it, one to each side,
 *   that ring on longer (a tail with width, mirrored so it stays centred);
 * - a faint room follows: a generated, seeded impulse (decaying, darkened noise, after a short
 *   pre-delay), the same in both ears and on every device and in every test;
 * - the phrase is gated to silence by its step's length, and everything passes a gentle low
 *   pass (no harsh highs), a modest master level and a limiter, so nothing ever clips.
 *
 * This module only builds node graphs. It works on any BaseAudioContext, so the same code that
 * plays in the page renders offline in e2e/reward-sound.spec.ts, which measures every step's
 * level, length and brightness and writes the WAV files the owner listens to. It imports
 * nothing at run time, for that reason.
 */
import type { SoundCue } from '../ladder.ts'

/** E5, the scale's degree 0. */
const ROOT_HZ = 659.255
/** E major pentatonic, in semitones above the root within one octave. */
const PENTATONIC = [0, 2, 4, 7, 9] as const

/** A degree of the app's scale (0 is E5, 5 is E6, -5 is E4) in Hz. */
export function frequencyOf(degree: number): number {
  const octave = Math.floor(degree / PENTATONIC.length)
  const step = degree - octave * PENTATONIC.length
  const semitones = octave * 12 + (PENTATONIC[step] ?? 0)
  return ROOT_HZ * 2 ** (semitones / 12)
}

/**
 * The partials of one note: a ratio to its pitch, a level, how much faster than the note it dies
 * away, and for the bloom (the glass ringing on after the strike) when it comes in and where.
 */
type Partial = { ratio: number; level: number; decay: number; delay?: number; pan?: number }

/**
 * The bloom: two quiet sines a few cents either side of the note, coming in just after the strike
 * and ringing longer, one a little to each side. They beat slowly against each other, so the note
 * opens into a soft, wide tail without the fixed colouring a room adds to a pure tone, and the
 * pair is mirrored, so the sound stays in the centre.
 */
function bloom(level: number): Partial[] {
  return [
    { ratio: 0.9942, level, decay: 1.5, delay: 0.014, pan: -0.45 },
    { ratio: 1.0058, level, decay: 1.5, delay: 0.014, pan: 0.45 },
  ]
}

const TIMBRES: Record<SoundCue['timbre'], { partials: readonly Partial[]; attack: number; lowpass: number; settle: number }> = {
  glass: {
    partials: [
      { ratio: 1, level: 1, decay: 1 },
      // A few cents sharp: a slow beat against the note, so it shimmers instead of beeping.
      { ratio: 1.0035, level: 0.32, decay: 0.85 },
      // A soft octave below: the glass's body, so a short note is never a bare sine.
      { ratio: 0.5, level: 0.05, decay: 0.7 },
      // The struck glass's inharmonic overtones: a crystalline edge that dies away first.
      { ratio: 2.76, level: 0.14, decay: 0.5 },
      { ratio: 5.4, level: 0.035, decay: 0.2 },
      ...bloom(0.2),
    ],
    attack: 0.004,
    lowpass: 5200,
    settle: 0,
  },
  round: {
    partials: [
      { ratio: 1, level: 1, decay: 1 },
      { ratio: 2, level: 0.14, decay: 0.6 },
      // A muted glass partial, so the miss is warm smoked glass, not a dull thud.
      { ratio: 2.76, level: 0.13, decay: 0.45 },
      ...bloom(0.14),
    ],
    attack: 0.012,
    lowpass: 2400,
    // The miss settles a little downward as it fades: it lands, it does not ring out.
    settle: 0.025,
  },
}

/** The shimmer: three very quiet high glass notes a breath apart, above the phrase. */
const SHIMMER = [
  { degree: 6, at: 0, ring: 460, level: 0.11 },
  { degree: 8, at: 70, ring: 440, level: 0.09 },
  { degree: 7, at: 140, ring: 440, level: 0.08 },
] as const
/** The shimmer fades in, airy, rather than arriving as separate high notes (s). */
const SHIMMER_SWELL = 0.09

/** No partial above this (Hz): nothing harsh, nothing near the top of hearing. */
const PARTIAL_CEILING = 5000
/** The room's share of the sound. */
const ROOM_LEVEL = 0.1
/** Below this (Hz) the phrase is thinned, so a chord never turns muddy or organ-like. */
const HIGHPASS = 180
/**
 * Higher notes sound louder to the ear at the same level, so each note is set a little lower the
 * higher it is (by this power of its pitch against the root): a run's ticks stay even as they
 * climb, and the top of the scale never turns piercing.
 */
const EQUAL_LOUDNESS = 0.2
/** The whole app's level: modest, so the loudest step peaks well under full scale. */
export const MASTER_LEVEL = 0.55
/** The limiter looks a few milliseconds ahead, which delays what it passes: the gate closes that much early. */
const LOOKAHEAD = 0.008

/** What a playing sound can do: stop at once (a skipped moment), with a fade short enough not to click. */
export type Voice = {
  /** When it is silent (context seconds). */
  readonly end: number
  stop: () => void
}

/** The app's output: one master level and a limiter, then the speakers. Built once per context. */
export type Chain = { readonly input: AudioNode }

export function createChain(context: BaseAudioContext): Chain {
  const master = context.createGain()
  master.gain.value = MASTER_LEVEL
  // A limiter: fast, hard knee, high ratio, a little under full scale. It only acts on a peak.
  const limiter = context.createDynamicsCompressor()
  limiter.threshold.value = -2
  limiter.knee.value = 0
  limiter.ratio.value = 20
  limiter.attack.value = 0.002
  limiter.release.value = 0.12
  master.connect(limiter)
  limiter.connect(context.destination)
  return { input: master }
}

/** A seeded pseudo-random source (mulberry32): the room's noise is the same every time. */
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

/** The room starts this long after the note (s): it follows the note instead of colouring its attack. */
const PRE_DELAY = 0.008

/** A short room: noise that decays to about 60 dB down over `length` seconds, darkened, the same in both ears. */
function roomImpulse(context: BaseAudioContext, length: number): AudioBuffer {
  const delay = Math.round(context.sampleRate * PRE_DELAY)
  const frames = delay + Math.max(1, Math.round(context.sampleRate * length))
  const buffer = context.createBuffer(1, frames, context.sampleRate)
  const data = buffer.getChannelData(0)
  const random = seeded(0x51a55)
  let smooth = 0
  for (let frame = delay; frame < frames; frame++) {
    const t = (frame - delay) / (frames - delay)
    // A one pole low pass on the noise: the room is warm, never hissy.
    smooth += 0.35 * (random() * 2 - 1 - smooth)
    data[frame] = smooth * Math.exp(-6.9 * t) * (1 - Math.exp(-(frame - delay) / 40))
  }
  // Unit energy, so the room's level is ROOM_LEVEL whatever its length.
  let energy = 0
  for (const sample of data) energy += sample * sample
  const scale = energy > 0 ? 1 / Math.sqrt(energy) : 0
  for (let frame = 0; frame < frames; frame++) data[frame] = (data[frame] ?? 0) * scale
  return buffer
}

/** One note's partials, each with its own swell or strike and exponential ring, into `bus`. */
function strike(context: BaseAudioContext, bus: AudioNode, { frequency, start, ring, level, swell, partials, attack, settle, stopAt }: { frequency: number; start: number; ring: number; level: number; swell: number; partials: readonly Partial[]; attack: number; settle: number; stopAt: number }): OscillatorNode[] {
  const oscillators: OscillatorNode[] = []
  for (const partial of partials) {
    const pitch = frequency * partial.ratio
    if (pitch > PARTIAL_CEILING) continue
    const oscillator = context.createOscillator()
    oscillator.type = 'sine'
    oscillator.frequency.value = pitch
    if (settle > 0) {
      oscillator.frequency.setValueAtTime(pitch * (1 + settle), start)
      oscillator.frequency.exponentialRampToValueAtTime(pitch, start + ring * 0.7)
    }
    const envelope = context.createGain()
    const peak = level * partial.level * (ROOT_HZ / frequency) ** EQUAL_LOUDNESS
    // Rings to about 40 dB down (e^-4.6) by the end of its ring, overtones sooner; the gate takes the rest.
    const tau = Math.max(0.004, (ring * partial.decay) / 4.6)
    const onset = start + (partial.delay ?? 0)
    // The bloom swells in over its own delay again, softly; the strike's partials take the attack.
    const rise = Math.max(attack, swell, (partial.delay ?? 0) * 2)
    envelope.gain.setValueAtTime(0, onset)
    envelope.gain.linearRampToValueAtTime(peak, onset + rise)
    envelope.gain.setTargetAtTime(0, onset + rise, tau)
    oscillator.connect(envelope)
    if (partial.pan === undefined) envelope.connect(bus)
    else {
      const side = context.createStereoPanner()
      side.pan.value = partial.pan
      envelope.connect(side)
      side.connect(bus)
    }
    oscillator.start(start)
    oscillator.stop(stopAt)
    oscillators.push(oscillator)
  }
  return oscillators
}

/**
 * Plays one step's sound into `chain` at `when` (context seconds), `lift` degrees up the scale
 * (an in-a-row step climbs it). Silent by the cue's duration, whatever its room: a gate closes
 * over the last few milliseconds, so nothing outlasts the step.
 */
export function playCue(context: BaseAudioContext, chain: Chain, cue: SoundCue, { when, lift = 0 }: { when: number; lift?: number }): Voice {
  const timbre = TIMBRES[cue.timbre]
  const end = when + cue.duration / 1000 - LOOKAHEAD
  const stopAt = end + 0.01

  // The phrase's notes and shimmer → a gentle low pass → dry and room → the gate → the app's master and limiter.
  const notes = context.createGain()
  notes.gain.value = cue.gain
  const body = context.createBiquadFilter()
  body.type = 'highpass'
  body.frequency.value = HIGHPASS
  body.Q.value = 0.5
  const tone = context.createBiquadFilter()
  tone.type = 'lowpass'
  tone.frequency.value = timbre.lowpass
  tone.Q.value = 0.5
  const gate = context.createGain()
  const fade = Math.min(0.03, (cue.duration / 1000) * 0.2)
  gate.gain.setValueAtTime(1, when)
  gate.gain.setValueAtTime(1, end - fade)
  gate.gain.linearRampToValueAtTime(0, end)
  notes.connect(body)
  body.connect(tone)
  tone.connect(gate)
  const room = context.createConvolver()
  room.normalize = false
  room.buffer = roomImpulse(context, cue.room / 1000)
  const wet = context.createGain()
  wet.gain.value = ROOM_LEVEL
  tone.connect(room)
  room.connect(wet)
  wet.connect(gate)
  gate.connect(chain.input)

  const oscillators: OscillatorNode[] = []
  for (const note of cue.notes) {
    oscillators.push(
      ...strike(context, notes, {
        frequency: frequencyOf(note.degree + lift),
        start: when + note.at / 1000,
        ring: note.ring / 1000,
        level: note.level,
        swell: cue.swell / 1000,
        partials: timbre.partials,
        attack: timbre.attack,
        settle: timbre.settle,
        stopAt,
      }),
    )
  }
  if (cue.shimmerAt !== null) {
    const glass = TIMBRES.glass
    for (const note of SHIMMER) {
      const start = when + (cue.shimmerAt + note.at) / 1000
      const ring = Math.min(note.ring / 1000, end - start)
      if (ring <= 0) continue
      // The shimmer stays where it is: it is already the highest thing in the app.
      oscillators.push(...strike(context, notes, { frequency: frequencyOf(note.degree), start, ring, level: note.level, swell: SHIMMER_SWELL, partials: glass.partials.slice(0, 2), attack: glass.attack, settle: 0, stopAt }))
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
      for (const oscillator of oscillators) {
        try {
          oscillator.stop(now + 0.015)
        } catch {
          // Already stopped.
        }
      }
    },
  }
}
