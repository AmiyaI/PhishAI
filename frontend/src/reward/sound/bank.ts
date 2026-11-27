/**
 * The recordings the reward sounds are played on: CC0 one-shots of real instruments (samples/,
 * listed with their sources and licences in samples/README.md, built by
 * scripts/reward-sounds.sh). A phrase names an instrument and a pitch; the player (sampler.ts)
 * plays that instrument's recording nearest the pitch, retuned.
 *
 * Pitches are sounding pitches in semitones on the MIDI scale (60 is C4, 261.6 Hz; 69 is A4,
 * 440 Hz), each measured from its master (the strongest partial of the strike, to the cent), so a
 * retuned note lands where the phrase says. The chimes are unpitched: their pitch is 0, as recorded.
 *
 * Imports nothing, so the offline render (e2e/reward-sound.spec.ts) loads it as it is.
 */

/** The instruments, each from one family of recordings. */
export type Instrument = 'felt' | 'glass' | 'frost' | 'marimba' | 'glock' | 'bell' | 'chimes' | 'chimesSlow'

export type Sample = {
  /** Its file is samples/<id>.mp3 (one file may serve two instruments, played with different tones). */
  readonly id: string
  readonly instrument: Instrument
  /** Its sounding pitch (MIDI semitones, fractional), measured from the master. */
  readonly pitch: number
  /** dB that makes it as loud as the instrument's other recordings: each master peaks at -1 dBFS, and their loudest 400 ms (K weighted) differ by up to 2 dB. */
  readonly gain: number
}

export const SAMPLES: readonly Sample[] = Object.freeze(
  [
    // Kenney, Interface Sounds `bong_001`: a soft, low, rounded thump (A♯3).
    { id: 'felt', instrument: 'felt', pitch: 58.41, gain: 0 },
    // Kenney, Interface Sounds `glass_001`: a glass tap, retuned down to A5 in its master; played darker and lower, the same glass frosted (a miss).
    { id: 'glass', instrument: 'glass', pitch: 81.0, gain: 0 },
    { id: 'glass', instrument: 'frost', pitch: 81.0, gain: 0 },
    // VSCO 2 CE, marimba (outrigger mallets, loud): C5, G5, B5, F6, C7.
    { id: 'marimba-c5', instrument: 'marimba', pitch: 72.05, gain: 0.1 },
    { id: 'marimba-g5', instrument: 'marimba', pitch: 78.98, gain: -0.4 },
    { id: 'marimba-b5', instrument: 'marimba', pitch: 83.0, gain: -1.7 },
    { id: 'marimba-f6', instrument: 'marimba', pitch: 88.98, gain: -0.5 },
    { id: 'marimba-c7', instrument: 'marimba', pitch: 96.0, gain: 2.3 },
    // VSCO 2 CE, glockenspiel (medium mallets): C6, G6, C7, as they sound (the library names them an octave lower).
    { id: 'glock-c6', instrument: 'glock', pitch: 84.12, gain: -1.3 },
    { id: 'glock-g6', instrument: 'glock', pitch: 91.12, gain: 0.3 },
    { id: 'glock-c7', instrument: 'glock', pitch: 96.16, gain: 0.9 },
    // VSCO 2 CE, tubular bell C (its strike tone C6).
    { id: 'bell-c6', instrument: 'bell', pitch: 84.07, gain: 0 },
    // VSCO 2 CE, wind chimes: a quick ascent and a slow one, each an octave down in its master.
    { id: 'chimes', instrument: 'chimes', pitch: 0, gain: 0 },
    { id: 'chimes-slow', instrument: 'chimesSlow', pitch: 0, gain: 0 },
  ].map((sample) => Object.freeze(sample as Sample)),
)

/**
 * Each instrument's tone: a low pass at `open` Hz for the strike, closing towards `ring` Hz from
 * `hold` ms with time constant `close` ms, with `poles` of slope (2: 12 dB an octave, 4: 24); and
 * every strike rises over `attack` ms, so a recording's first sample never lands as a click (the
 * glass, the most frequent, a little softer, so it never pokes). A struck bar's upper partials die first; this keeps the
 * strike's crisp edge and stops a ringing overtone tiring the ear.
 */
export type Tone = { readonly open: number; readonly ring: number; readonly hold: number; readonly close: number; readonly poles: 2 | 4; readonly attack: number }

export const TONES: Readonly<Record<Instrument, Tone>> = Object.freeze({
  felt: Object.freeze({ open: 4000, ring: 1800, hold: 10, close: 20, poles: 2, attack: 1.5 }),
  glass: Object.freeze({ open: 9000, ring: 6000, hold: 3, close: 8, poles: 2, attack: 2 }),
  frost: Object.freeze({ open: 1800, ring: 1000, hold: 2, close: 10, poles: 2, attack: 1.5 }),
  marimba: Object.freeze({ open: 9000, ring: 3600, hold: 8, close: 16, poles: 2, attack: 1.5 }),
  glock: Object.freeze({ open: 4000, ring: 2800, hold: 2, close: 6, poles: 4, attack: 1.5 }),
  bell: Object.freeze({ open: 7000, ring: 3200, hold: 10, close: 30, poles: 2, attack: 1.5 }),
  chimes: Object.freeze({ open: 2600, ring: 2600, hold: 0, close: 1, poles: 4, attack: 1.5 }),
  chimesSlow: Object.freeze({ open: 2600, ring: 2600, hold: 0, close: 1, poles: 4, attack: 1.5 }),
})
