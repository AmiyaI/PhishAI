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
 * E F♯ G♯ B C♯; degree 0 is E5, 659 Hz, five degrees to the octave: synth.ts `frequencyOf`),
 * so every step sounds in the same key and an in-a-row step can climb it.
 */
export type SoundNote = {
  readonly degree: number
  /** When it is struck, in ms from the start of the sound. */
  readonly at: number
  /** How long it rings, in ms, to about 50 dB down. */
  readonly ring: number
  /** Its level against the sound's other notes, 0 to 1. */
  readonly level: number
}

/** A step's sound: a short phrase of glass notes, silent by `duration`. */
export type SoundCue = {
  readonly notes: readonly SoundNote[]
  /** Everything, ring and room included, has faded to silence by then (ms): the step's sound length. */
  readonly duration: number
  /** The phrase's level, 0 to 1, before the app's quiet master level: the frequent Tick is the quietest. */
  readonly gain: number
  /** `glass`: a bright, ringing glass note with one faint inharmonic overtone. `round`: a soft, low, rounded note (a miss, never a buzzer). */
  readonly timbre: 'glass' | 'round'
  /** ms the notes take to swell in (a chord that blooms); 0 strikes them. */
  readonly swell: number
  /** A soft shimmer of very quiet high glass above the phrase, from this many ms, or null. */
  readonly shimmerAt: number | null
  /** The room around the notes: the length of its tail, in ms. */
  readonly room: number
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
    // One soft, low, round note (E4), 140 ms: different from success, never a buzzer.
    sound: { notes: [{ degree: -5, at: 0, ring: 140, level: 1 }], duration: 140, gain: 0.062, timbre: 'round', swell: 12, shimmerAt: null, room: 70 },
    haptic: null,
  },
  tick: {
    rank: 1,
    name: 'Tick',
    usedFor: 'A right answer: the tick, the XP rising into the counter, its segment of the round bar lit',
    motion: { duration: 180, stagger: 0, countUp: 300, total: 480 },
    // One short, quiet glass note (F♯5), 120 ms; it climbs the scale with the answers in a row (sound/cues.ts).
    sound: { notes: [{ degree: 1, at: 0, ring: 115, level: 1 }], duration: 120, gain: 0.08, timbre: 'glass', swell: 0, shimmerAt: null, room: 25 },
    haptic: [10],
  },
  glint: {
    rank: 2,
    name: 'Glint',
    usedFor: 'A hard one caught; 3, 5 and 8 right in a row: one thin light sweeps once',
    motion: { duration: 300, stagger: 0, countUp: 300, total: 600 },
    // Two notes, the second higher (B5, E6), 200 ms; the run marks climb: 3 ends on F♯6, 5 on G♯6, 8 on B6.
    sound: { notes: [{ degree: 3, at: 0, ring: 130, level: 0.95 }, { degree: 5, at: 70, ring: 130, level: 1 }], duration: 200, gain: 0.09, timbre: 'glass', swell: 0, shimmerAt: null, room: 90 },
    haptic: [15],
  },
  glow: {
    rank: 3,
    name: 'Glow',
    usedFor: 'A round complete; a level reached; an achievement earned: the summary panel lights in reading order',
    motion: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    // Three rising notes that ring into each other (G♯5, B5, E6), 450 ms.
    sound: {
      notes: [
        { degree: 2, at: 0, ring: 430, level: 1 },
        { degree: 3, at: 95, ring: 340, level: 0.85 },
        { degree: 5, at: 190, ring: 255, level: 1 },
      ],
      duration: 450,
      gain: 0.106,
      timbre: 'glass',
      swell: 0,
      shimmerAt: null,
      room: 220,
    },
    haptic: [15, 40, 15],
  },
  refraction: {
    rank: 4,
    name: 'Refraction',
    usedFor: 'A new title; a hidden achievement found: the biggest thing forms last and a band of light passes through it',
    motion: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    // Three notes (B5, E6, G♯6) and a soft shimmer above them, 700 ms.
    sound: {
      notes: [
        { degree: 3, at: 0, ring: 560, level: 0.7 },
        { degree: 5, at: 105, ring: 540, level: 0.82 },
        { degree: 7, at: 210, ring: 480, level: 1 },
      ],
      duration: 700,
      gain: 0.14,
      timbre: 'glass',
      swell: 0,
      shimmerAt: 200,
      room: 320,
    },
    haptic: [15, 40, 25],
  },
  spectrum: {
    rank: 5,
    name: 'Spectrum',
    usedFor: 'A module mastered; a certificate earned (later releases): the light splits into a full spectrum',
    motion: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
    // A gentle four-note chord (G♯5, B5, E6, G♯6) that swells and fades, with a shimmer, 1.2 s.
    sound: {
      notes: [
        { degree: 2, at: 0, ring: 1100, level: 0.85 },
        { degree: 3, at: 45, ring: 1080, level: 0.85 },
        { degree: 5, at: 90, ring: 1060, level: 0.9 },
        { degree: 7, at: 135, ring: 1040, level: 1 },
      ],
      duration: 1200,
      gain: 0.138,
      timbre: 'glass',
      swell: 290,
      shimmerAt: 280,
      room: 420,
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
