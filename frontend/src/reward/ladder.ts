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
 * of glass notes on one pentatonic scale, synthesised in the page (reward/sound/synth.ts, no
 * audio files), and a pattern for navigator.vibrate. Both are off until the learner turns them
 * on (reward/sound/), and each is silent by its step's sound length (ladder.test.ts and the
 * offline render in e2e/reward-sound.spec.ts hold them to it).
 */
import type { CSSProperties } from 'react'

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
 * One note of a step's sound. Pitch is a degree of the app's one scale (E major pentatonic,
 * E F♯ G♯ B C♯; degree 0 is E4, 330 Hz, five degrees to the octave: synth.ts `frequencyOf`),
 * so every step sounds in the same key and an in-a-row step can climb it.
 */
export type SoundNote = {
  readonly degree: number
  /** When it is struck, in ms from the start of the sound. */
  readonly at: number
  /** How long it rings, in ms, to about 30 dB down (the step's gate fades the rest). */
  readonly ring: number
  /** Its level against the sound's other notes, 0 to 1. */
  readonly level: number
  /** ms it takes to swell in, bowed rather than struck; the cue's `swell` when absent. */
  readonly swell?: number
  /** Semitones above its degree, for a note outside the scale (a chord of the rare steps: the fourth's A, the seventh's D♯); 0 when absent. */
  readonly semitones?: number
}

/** A step's sound: a short phrase of struck glass notes, silent by `duration`. */
export type SoundCue = {
  /** In the order they are struck. The phrase's top line never falls: each strike's highest note is at or above the one before. */
  readonly notes: readonly SoundNote[]
  /** Everything, ring and room included, has faded to silence by then (ms): the step's sound length, never longer than the step's motion. */
  readonly duration: number
  /** The phrase's level, 0 to 1, before the app's master level: each step about 2.5 dB louder, as heard, than the one below (measured in e2e/reward-sound.spec.ts). */
  readonly gain: number
  /** `glass`: a struck glass note, a crisp strike that settles into a clear ring. `round`: a soft, low, rounded note (a miss, never a buzzer). */
  readonly timbre: 'glass' | 'round'
  /** ms the notes take to swell in (a chord that blooms); 0 strikes them. */
  readonly swell: number
  /** A shimmer of quiet high glass above the phrase, from this many ms, or null. */
  readonly shimmerAt: number | null
  /** The room around the notes: the length of its tail, in ms. */
  readonly room: number
  /** The room's share of the sound, 0 to 1: more space for the rarer steps. */
  readonly space: number
  /** A quiet glass an octave above every note, at this level against it (0 for none): the glint's light. */
  readonly octave: number
  /** How hard the mallet strikes, 0 to 1: the frequent Tick is struck softly, so it never tires the ear. */
  readonly bite: number
  /** dB added per degree the sound is lifted (a run climbing): a run builds as well as rises. */
  readonly climb: number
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
    // Two light taps on frosted glass that fall a step (E4, C♯4): unmistakably the same glass as a success, touched lightly and falling, soft and kind, never a buzzer.
    sound: {
      notes: [
        { degree: 0, at: 0, ring: 190, level: 1 },
        { degree: -1, at: 62, ring: 138, level: 0.8 },
      ],
      duration: 200,
      gain: 0.2,
      timbre: 'round',
      swell: 0,
      shimmerAt: null,
      room: 170,
      space: 0.15,
      octave: 0,
      bite: 0.6,
      climb: 0,
    },
    haptic: null,
  },
  tick: {
    rank: 1,
    name: 'Tick',
    usedFor: 'A right answer: the tick, the XP rising into the counter, its segment of the round bar lit',
    motion: { duration: 180, stagger: 0, countUp: 300, total: 480 },
    // One struck glass note (F♯4), clear and warm, in the same airy space as every step; it climbs the scale one note per answer in a row, a little louder each step (sound/cues.ts).
    sound: {
      notes: [
        { degree: 1, at: 0, ring: 300, level: 1 },
      ],
      duration: 360,
      gain: 0.255,
      timbre: 'glass',
      swell: 0,
      shimmerAt: null,
      room: 330,
      space: 0.15,
      octave: 0,
      bite: 0.45,
      climb: 0.5,
    },
    haptic: [10],
  },
  glint: {
    rank: 2,
    name: 'Glint',
    usedFor: 'A hard one caught; 3, 5 and 8 right in a row: one thin light sweeps once',
    motion: { duration: 300, stagger: 0, countUp: 300, total: 600 },
    // Two notes, the second higher: the run's note (B4), and the light catching it an octave up (B5); the run marks step up and grow richer: 3 lands on B4, 5 on E5 with a fourth under it, 8 on B5 over an E major triad.
    sound: {
      notes: [
        { degree: 3, at: 0, ring: 480, level: 1 },
        { degree: 8, at: 72, ring: 440, level: 0.45 },
      ],
      duration: 600,
      gain: 0.28,
      timbre: 'glass',
      swell: 0,
      shimmerAt: null,
      room: 520,
      space: 0.27,
      octave: 0,
      bite: 0.8,
      climb: 0.4,
    },
    haptic: [15],
  },
  glow: {
    rank: 3,
    name: 'Glow',
    usedFor: 'A round complete; a level reached; an achievement earned: the summary panel lights in reading order',
    motion: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    // Round complete resolves the run with a real cadence: a suspended chord topped by B5 (where the longest run ends), its A falling to G♯ as the top rises to E6, the open E major chord ringing out and fading slowly.
    sound: {
      notes: [
        { degree: 0, at: 0, ring: 520, level: 0.38 },
        { degree: 0, at: 8, ring: 520, level: 0.38, semitones: 5 },
        { degree: 3, at: 16, ring: 520, level: 0.36 },
        { degree: 8, at: 24, ring: 560, level: 0.5 },
        { degree: 0, at: 228, ring: 1420, level: 0.4 },
        { degree: 2, at: 232, ring: 1400, level: 0.44 },
        { degree: 5, at: 238, ring: 1400, level: 0.42 },
        { degree: 7, at: 244, ring: 1390, level: 0.36 },
        { degree: 8, at: 250, ring: 1380, level: 0.3 },
        { degree: 10, at: 258, ring: 1420, level: 0.56 },
      ],
      duration: 1700,
      gain: 0.264,
      timbre: 'glass',
      swell: 0,
      shimmerAt: null,
      room: 1400,
      space: 0.34,
      octave: 0,
      bite: 1,
      climb: 0,
    },
    haptic: [15, 40, 15],
  },
  refraction: {
    rank: 4,
    name: 'Refraction',
    usedFor: 'A new title; a hidden achievement found: the biggest thing forms last and a band of light passes through it',
    motion: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    // A new title, IV to I (the amen cadence): an A major chord rings into E major across two octaves, its top E6 ringing, with a shimmer above. A ceremony, not a repeat of round complete.
    sound: {
      notes: [
        { degree: 0, at: 0, ring: 620, level: 0.4, semitones: 5 },
        { degree: 4, at: 7, ring: 620, level: 0.38 },
        { degree: 5, at: 14, ring: 620, level: 0.4 },
        { degree: 5, at: 21, ring: 600, level: 0.34, semitones: 5 },
        { degree: 0, at: 190, ring: 1500, level: 0.46 },
        { degree: 2, at: 196, ring: 1490, level: 0.42 },
        { degree: 3, at: 202, ring: 1490, level: 0.4 },
        { degree: 5, at: 208, ring: 1480, level: 0.42 },
        { degree: 7, at: 214, ring: 1480, level: 0.38 },
        { degree: 10, at: 222, ring: 1480, level: 0.5 },
      ],
      duration: 1850,
      gain: 0.307,
      timbre: 'glass',
      swell: 0,
      shimmerAt: 420,
      room: 1500,
      space: 0.38,
      octave: 0,
      bite: 0.8,
      climb: 0,
    },
    haptic: [15, 40, 25],
  },
  spectrum: {
    rank: 5,
    name: 'Spectrum',
    usedFor: 'A module mastered; a certificate earned (later releases): the light splits into a full spectrum',
    motion: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
    // The rarest: a quick rising sweep onto E major with its seventh and ninth (D♯, F♯), open and luminous across two octaves, then a long shimmer spreading above as it rings.
    sound: {
      notes: [
        { degree: 5, at: 0, ring: 560, level: 0.36 },
        { degree: 7, at: 34, ring: 560, level: 0.36 },
        { degree: 8, at: 68, ring: 560, level: 0.38 },
        { degree: 9, at: 102, ring: 560, level: 0.38 },
        { degree: 0, at: 150, ring: 1800, level: 0.48 },
        { degree: 3, at: 165, ring: 1790, level: 0.4 },
        { degree: 3, at: 180, ring: 1780, level: 0.3, semitones: 16 },
        { degree: 6, at: 195, ring: 1780, level: 0.32 },
        { degree: 7, at: 210, ring: 1770, level: 0.34 },
        { degree: 10, at: 226, ring: 1760, level: 0.44 },
      ],
      duration: 2000,
      gain: 0.41,
      timbre: 'glass',
      swell: 0,
      shimmerAt: 330,
      room: 1800,
      space: 0.42,
      octave: 0,
      bite: 0.5,
      climb: 0,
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
