/**
 * Which way a step's sound is played: how far up the scale (`lift`, in degrees of synth.ts's
 * pentatonic scale). The sounds themselves are the ladder's (ladder.ts), one per step.
 *
 * - A run climbs the scale one note per right answer in a row: F♯4, G♯4, B4, C♯5, E5, F♯5, G♯5,
 *   B5 over eight, a little louder each step (synth.ts CLIMB_DB), and stays at B5 after that. A
 *   run mark's glint steps onto the run's note from the one below it: 3 in a row lands on B4, 5 on
 *   E5, 8 on B5, so every milestone is the next step of the same climb, never a jump away and back.
 * - Never the same sound more than twice in a row: a third is one degree higher, except a miss,
 *   which goes a degree lower: a third miss in a row must never sound like progress (`varied`).
 *
 * Imports only types, so the offline render (e2e/reward-sound.spec.ts) loads it as it is.
 */
import type { Step } from '../ladder.ts'

/** A run mark's glint lands on the run's note (the glint's own top note is B4, the run's third). */
export const MARK_LIFT: Readonly<Record<number, number>> = Object.freeze({ 3: 0, 5: 2, 8: 5 })
/** A tick climbs one degree per right answer in a row, up to this, so a whole run rises steadily and tops out at B5 (under 1 kHz). */
export const TICK_CLIMB = 7

/**
 * The harmony a run mark's glint gains under the note it lands on, in degrees below it: 3 in a
 * row is the plain two notes, 5 adds the fourth below (an open interval), 8 a warm E major triad.
 * Each milestone is richer than the last, not only higher.
 */
export const MARK_HARMONY: Readonly<Record<number, readonly number[]>> = Object.freeze({ 3: Object.freeze([]), 5: Object.freeze([-2]), 8: Object.freeze([-1, -3]) })

/** The harmony an answer's moment adds under its sound's last note (MARK_HARMONY), none but at a run mark. */
export function answerHarmony(moment: { step: Step; mark: number | null }): readonly number[] {
  return moment.step === 'glint' && moment.mark !== null ? (MARK_HARMONY[moment.mark] ?? []) : []
}

/** How far up its step's sound an answer's moment plays. */
export function answerLift(moment: { step: Step; run: number; mark: number | null }): number {
  if (moment.step === 'glint') return moment.mark === null ? 0 : (MARK_LIFT[moment.mark] ?? 0)
  if (moment.step === 'tick') return Math.min(Math.max(moment.run, 1) - 1, TICK_CLIMB)
  return 0
}

/** The key of a sound as heard: its step and its lift. */
export function soundKey(step: Step, lift: number): string {
  return `${step}:${String(lift)}`
}

/** `lift`, moved a degree at a time until the sound is not the same as both of the last two heard: up for a success, down for a miss (never rising). */
export function varied(recent: readonly string[], step: Step, lift: number): number {
  const away = step === 'steady' ? -1 : 1
  let value = lift
  while (recent.length >= 2 && recent.at(-1) === soundKey(step, value) && recent.at(-2) === soundKey(step, value)) value += away
  return value
}
