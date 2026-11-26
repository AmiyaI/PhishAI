/**
 * The intensity ladder: every reward moment in the app plays exactly one of these steps, and a
 * step's values live only here. Light through a prism: a small win is a tick, a rarer one a
 * glint, a finished round a glow, a new title a refraction, and the rarest (a module mastered, a
 * certificate, later) the full spectrum. Small for common, big for rare.
 *
 * The motion values reach the page through `stepStyle` (custom properties on the moment's root),
 * and styles/moments.css takes every duration and delay from them, so no moment can borrow a
 * bigger step's timing (scripts/design-rules.test.ts holds the stylesheet to that). Moving a
 * moment to another step is an owner decision, recorded in docs/design-rules.md (B4).
 *
 * Every value is the approved proposal's (ladder.test.ts holds each step to its own limits), with
 * two owner decisions for stronger peaks, recorded in B4: a round complete with a level reached
 * runs to about 1.8 s in all (Glow's total; the proposal said 900 ms), and a new title to 2 s
 * (Refraction's total; the proposal said 700 ms). The step's own movement stays the proposal's.
 *
 * Each step also has its one sound and its one vibration, here and nowhere else: a short phrase
 * played on recordings of real instruments (CC0 one-shots: a glass tap, marimba, glockenspiel,
 * tubular bell and wind chimes, reward/sound/bank.ts, sequenced and retuned in the page by
 * reward/sound/sampler.ts), and a pattern for navigator.vibrate. Both are off until the learner
 * turns them on (reward/sound/), and each is silent by its step's sound length (ladder.test.ts and
 * the offline render in e2e/reward-sound.spec.ts hold them to it).
 */
import type { CSSProperties } from 'react'
import type { Instrument } from './sound/bank.ts'

export const STEPS = ['steady', 'tick', 'glint', 'glow', 'refraction', 'spectrum'] as const
export type Step = (typeof STEPS)[number]

/** A step's motion, in milliseconds. */
export type StepMotion = {
  /** The step's own movement: a panel's fade, a chip's rise, a light's sweep, a seal forming. */
  readonly duration: number
  /** Between the parts of a sequence that arrive in reading order. 0 when the step has one part. */
  readonly stagger: number
  /** A number counting up to its new value (XP). 0 when the step changes no number. */
  readonly countUp: number
  /** Everything the step plays has finished by then. Nothing waits for it: controls work from the first frame. */
  readonly total: number
}

/**
 * One note of a step's sound: an instrument at a pitch. Pitches are sounding MIDI semitones (60
 * is C4, 72 C5, 84 C6, 96 C7), all in C major; the player retunes the instrument's nearest
 * recording to it (sound/sampler.ts), and a lifted phrase (a run climbing) moves up the C major
 * scale a degree per step.
 */
export type SoundNote = {
  readonly instrument: Instrument
  /** Sounding pitch, MIDI semitones (unpitched chimes: 0, as recorded). */
  readonly pitch: number
  /** When it starts, in ms from the start of the sound. */
  readonly at: number
  /** Its level, in dB against the phrase (0 at most). */
  readonly level: number
  /** How long it sounds, in ms, its fade included: silent by `at + length`. */
  readonly length: number
  /** The fade that ends it, in ms (a smooth raised cosine, so no tail stops dead). */
  readonly fade: number
  /** ms it takes to swell in, instead of the recording's own strike; 0 or absent strikes it. */
  readonly swell?: number
  /** Stays where it is when the phrase is lifted (a shimmer above, not part of the melody). */
  readonly fixed?: boolean
}

/** A step's sound: a short phrase of recorded notes, silent by `duration`. */
export type SoundCue = {
  /** In the order they start. The phrase's top line never falls: each strike's highest note (sound/sampler.ts `topLine`) at or above the one before. */
  readonly notes: readonly SoundNote[]
  /** Everything has faded to silence by then (ms): the step's sound length, never longer than the step's motion. */
  readonly duration: number
  /** The phrase's level, in dB before the app's master level: each step clearly louder, as heard, than the one below (measured in e2e/reward-sound.spec.ts). */
  readonly gain: number
  /** dB added per step the sound is lifted (a run climbing): a run builds as well as rises. */
  readonly climb: number
  /** The room around the notes: the length of its tail, in ms (cut at `duration` regardless). */
  readonly room: number
  /** The room's share of the sound, 0 to 1: more space for the rarer steps. */
  readonly space: number
}
/** A vibration pattern for navigator.vibrate (on, off, on... in ms), or null for none. */
export type HapticPattern = readonly number[]

export type StepValues = {
  /** 0 to 5: a moment may never play a step above its own. */
  readonly rank: number
  readonly name: string
  readonly usedFor: string
  readonly motion: StepMotion
  /** The step's one sound, played only when the learner turned sound on. */
  readonly sound: SoundCue
  /** The step's one vibration, only when turned on and the device can; null for none (a miss). */
  readonly haptic: HapticPattern | null
}

function freeze(values: Record<Step, StepValues>): Readonly<Record<Step, StepValues>> {
  for (const step of STEPS) {
    const { motion, sound, haptic } = values[step]
    Object.freeze(motion)
    for (const note of sound.notes) Object.freeze(note)
    Object.freeze(sound.notes)
    Object.freeze(sound)
    if (haptic) Object.freeze(haptic)
    Object.freeze(values[step])
  }
  return Object.freeze(values)
}

export const LADDER: Readonly<Record<Step, StepValues>> = freeze({
  steady: {
    rank: 0,
    name: 'Steady',
    usedFor: 'A wrong answer: no light, the warning signs marked in the message',
    motion: { duration: 200, stagger: 0, countUp: 0, total: 200 },
    // A frosted glass knock that falls a third (G4, E4) over a soft low felt thump (G3, Kenney's bong): kind, never a buzzer. A third miss in a row goes a degree lower, never higher (sound/cues.ts).
    sound: {
      notes: [
        { instrument: 'felt', pitch: 55, at: 0, level: -6, length: 190, fade: 100 },
        { instrument: 'frost', pitch: 67, at: 0, level: 0, length: 180, fade: 110 },
        { instrument: 'frost', pitch: 64, at: 60, level: -3, length: 140, fade: 100 },
      ],
      duration: 200,
      gain: -13.8,
      climb: 0,
      room: 180,
      space: 0.2,
    },
    haptic: null,
  },
  tick: {
    rank: 1,
    name: 'Tick',
    usedFor: 'A right answer: the tick, the XP rising into the counter, its segment of the round bar lit',
    motion: { duration: 180, stagger: 0, countUp: 300, total: 480 },
    // One glass tap (D5), short and warm; a run climbs the notes of C major one degree per right answer in a row, a full octave to D6 at eight, a little louder each step (sound/cues.ts).
    sound: {
      notes: [
        { instrument: 'glass', pitch: 74, at: 0, level: 0, length: 330, fade: 210 },
      ],
      duration: 360,
      gain: -12.2,
      climb: 0.25,
      room: 340,
      space: 0.14,
    },
    haptic: [10],
  },
  glint: {
    rank: 2,
    name: 'Glint',
    usedFor: 'A hard one caught; 3, 5 and 8 right in a row: one thin light sweeps once',
    motion: { duration: 300, stagger: 0, countUp: 300, total: 600 },
    // Two notes a fourth apart, the second higher (A4, D5): a soft marimba grace note, and on the beat the right answer's own glass tap on the marimba's second note, lit an octave up by a quiet glockenspiel. A run mark lands on the run's note: 3 in a row on F5, 5 on A5, 8 on D6 over a G major chord.
    sound: {
      notes: [
        { instrument: 'marimba', pitch: 69, at: 0, level: -12, length: 560, fade: 380 },
        { instrument: 'glass', pitch: 74, at: 45, level: 0, length: 330, fade: 210 },
        { instrument: 'glock', pitch: 86, at: 48, level: -16, length: 552, fade: 380 },
        { instrument: 'marimba', pitch: 74, at: 52, level: -5, length: 548, fade: 380 },
      ],
      duration: 600,
      gain: -10.1,
      climb: 0.15,
      room: 540,
      space: 0.34,
    },
    haptic: [15],
  },
  glow: {
    rank: 3,
    name: 'Glow',
    usedFor: 'A round complete; a level reached; an achievement earned: the summary panel lights in reading order',
    motion: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    // Round complete: from where a full run ends, D6 rises to G6 and resolves up onto C, 150 ms apart, the marimba and the glockenspiel in unison so the line is heard where it is (each passing note short so nothing rubs), landing on a C major chord in root position: C6 and C7 on top, E6 and G6 inside, a soft felt C4 and marimba C5 under it, lightly strummed, ringing out to the end.
    sound: {
      notes: [
        { instrument: 'marimba', pitch: 86, at: 0, level: -2, length: 450, fade: 300 },
        { instrument: 'glock', pitch: 86, at: 6, level: -7, length: 450, fade: 300 },
        { instrument: 'marimba', pitch: 91, at: 150, level: -2, length: 400, fade: 280 },
        { instrument: 'glock', pitch: 91, at: 156, level: -7, length: 400, fade: 280 },
        { instrument: 'felt', pitch: 60, at: 300, level: -6, length: 500, fade: 350 },
        { instrument: 'marimba', pitch: 72, at: 302, level: -12, length: 1300, fade: 900 },
        { instrument: 'marimba', pitch: 84, at: 306, level: -2, length: 1300, fade: 900 },
        { instrument: 'glock', pitch: 88, at: 314, level: -11, length: 1380, fade: 900 },
        { instrument: 'glock', pitch: 91, at: 320, level: -11, length: 1370, fade: 900 },
        { instrument: 'glock', pitch: 96, at: 330, level: 0, length: 1370, fade: 900 },
      ],
      duration: 1700,
      gain: -8,
      climb: 0,
      room: 1600,
      space: 0.44,
    },
    haptic: [15, 40, 15],
  },
  refraction: {
    rank: 4,
    name: 'Refraction',
    usedFor: 'A new title; a hidden achievement found: the biggest thing forms last and a band of light passes through it',
    motion: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    // A new title, a cadence of its own: an F major chord on the marimba (IV) blooms into C major (I), lightly strummed, the glockenspiel lighting it (C6, E6, G6) and rising to C7, then a high E7 that rings, the wind chimes shimmering above.
    sound: {
      notes: [
        { instrument: 'marimba', pitch: 77, at: 0, level: -4, length: 600, fade: 400 },
        { instrument: 'marimba', pitch: 81, at: 10, level: -4, length: 590, fade: 400 },
        { instrument: 'marimba', pitch: 84, at: 20, level: -3, length: 580, fade: 400 },
        { instrument: 'marimba', pitch: 72, at: 260, level: -3, length: 1000, fade: 700 },
        { instrument: 'glock', pitch: 84, at: 266, level: -11, length: 1580, fade: 950 },
        { instrument: 'marimba', pitch: 76, at: 272, level: -4, length: 990, fade: 700 },
        { instrument: 'glock', pitch: 88, at: 278, level: -11, length: 1570, fade: 950 },
        { instrument: 'marimba', pitch: 79, at: 284, level: -4, length: 980, fade: 700 },
        { instrument: 'glock', pitch: 91, at: 290, level: -10, length: 1560, fade: 950 },
        { instrument: 'chimes', pitch: 0, at: 320, level: -8, length: 1530, fade: 900, swell: 200, fixed: true },
        { instrument: 'glock', pitch: 96, at: 410, level: -6, length: 1440, fade: 900 },
        { instrument: 'glock', pitch: 100, at: 550, level: -7, length: 1300, fade: 900 },
      ],
      duration: 1850,
      gain: -7.1,
      climb: 0,
      room: 1700,
      space: 0.48,
    },
    haptic: [15, 40, 25],
  },
  spectrum: {
    rank: 5,
    name: 'Spectrum',
    usedFor: 'A module mastered; a certificate earned (later releases): the light splits into a full spectrum',
    motion: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
    // The rarest, unhurried and warm: an open fifth on the marimba (C5, G5) under a tubular bell's C6 swelling in; then a Cmaj9 chord on the glockenspiel (C6, E6, G6, B6, D7) strums slowly open above it while the wind chimes' slow ascent spreads in a wide room.
    sound: {
      notes: [
        { instrument: 'marimba', pitch: 72, at: 0, level: -7, length: 1000, fade: 700 },
        { instrument: 'bell', pitch: 84, at: 0, level: -1, length: 2000, fade: 1200, swell: 400 },
        { instrument: 'marimba', pitch: 79, at: 14, level: -7, length: 990, fade: 700 },
        { instrument: 'glock', pitch: 84, at: 380, level: -13, length: 1620, fade: 1000 },
        { instrument: 'chimesSlow', pitch: 0, at: 400, level: -5, length: 1600, fade: 900, swell: 600, fixed: true },
        { instrument: 'glock', pitch: 88, at: 450, level: -13, length: 1550, fade: 1000 },
        { instrument: 'glock', pitch: 91, at: 520, level: -12, length: 1480, fade: 1000 },
        { instrument: 'glock', pitch: 95, at: 590, level: -13, length: 1410, fade: 1000 },
        { instrument: 'glock', pitch: 98, at: 660, level: -12, length: 1340, fade: 1000 },
      ],
      duration: 2000,
      gain: 1.5,
      climb: 0,
      room: 1800,
      space: 0.56,
    },
    haptic: [20, 50, 20, 50, 40],
  },
})

/** Steps 3 and up (Glow, Refraction, Spectrum) play only when something closes: never on an answer mid round. */
export const MID_ROUND_CEILING: Step = 'glint'

/** At most this many Glints in one round: a glint stays rare enough to notice. */
export const GLINTS_PER_ROUND = 3

export function rankOf(step: Step): number {
  return LADDER[step].rank
}

/** The higher of two steps. */
export function higher(a: Step, b: Step): Step {
  return rankOf(a) >= rankOf(b) ? a : b
}

/** `step`, held to at most `ceiling`. */
export function capped(step: Step, ceiling: Step): Step {
  return rankOf(step) <= rankOf(ceiling) ? step : ceiling
}

/** Something a screen has to say, at the step it would earn alone. */
export type Candidate = { readonly step: Step; readonly line: string }

/**
 * One step per screen. When several things happen at once, the highest plays once and every
 * line is still said in words, the played one first. Never an empty screen: no candidate is Steady.
 */
export function playOnce(candidates: readonly Candidate[]): { step: Step; lines: string[] } {
  if (candidates.length === 0) return { step: 'steady', lines: [] }
  const step = candidates.reduce<Step>((top, candidate) => higher(top, candidate.step), 'steady')
  const first = candidates.findIndex((candidate) => candidate.step === step)
  const ordered = [candidates[first], ...candidates.filter((_, index) => index !== first)]
  return { step, lines: ordered.flatMap((candidate) => (candidate ? [candidate.line] : [])) }
}

/** The step's motion as custom properties for the moment's root: styles/moments.css times everything from these. */
export function stepStyle(step: Step): CSSProperties {
  const { duration, stagger, countUp } = LADDER[step].motion
  return {
    '--step-duration': `${String(duration)}ms`,
    '--step-stagger': `${String(stagger)}ms`,
    '--step-count': `${String(countUp)}ms`,
  } as CSSProperties
}
