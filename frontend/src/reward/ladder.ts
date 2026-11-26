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
 * Sound and vibration are not part of the site yet: each step has a `sound` and a `haptic` slot,
 * empty for now, so they attach to this one table when they arrive, and nowhere else.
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

/** A short synthesised phrase (a later release, behind a setting that is off by default). */
export type SoundCue = { readonly notes: readonly number[]; readonly duration: number; readonly gain: number }
/** A vibration pattern for navigator.vibrate (a later release, Android only, behind a setting). */
export type HapticPattern = readonly number[]

export type StepValues = {
  /** 0 to 5: a moment may never play a step above its own. */
  readonly rank: number
  readonly name: string
  readonly usedFor: string
  readonly motion: StepMotion
  /** Empty until sound ships; one cue per step. */
  readonly sound: SoundCue | null
  /** Empty until vibration ships; one pattern per step. */
  readonly haptic: HapticPattern | null
}

function freeze(values: Record<Step, StepValues>): Readonly<Record<Step, StepValues>> {
  for (const step of STEPS) {
    Object.freeze(values[step].motion)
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
    sound: null,
    haptic: null,
  },
  tick: {
    rank: 1,
    name: 'Tick',
    usedFor: 'A right answer: the tick, the XP rising into the counter, its segment of the round bar lit',
    motion: { duration: 180, stagger: 0, countUp: 300, total: 480 },
    sound: null,
    haptic: null,
  },
  glint: {
    rank: 2,
    name: 'Glint',
    usedFor: 'A hard one caught; 3, 5 and 8 right in a row: one thin light sweeps once',
    motion: { duration: 300, stagger: 0, countUp: 300, total: 600 },
    sound: null,
    haptic: null,
  },
  glow: {
    rank: 3,
    name: 'Glow',
    usedFor: 'A round complete; a level reached; an achievement earned: the summary panel lights in reading order',
    motion: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    sound: null,
    haptic: null,
  },
  refraction: {
    rank: 4,
    name: 'Refraction',
    usedFor: 'A new title; a hidden achievement found: the biggest thing forms last and a band of light passes through it',
    motion: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    sound: null,
    haptic: null,
  },
  spectrum: {
    rank: 5,
    name: 'Spectrum',
    usedFor: 'A module mastered; a certificate earned (later releases): the light splits into a full spectrum',
    motion: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
    sound: null,
    haptic: null,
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
