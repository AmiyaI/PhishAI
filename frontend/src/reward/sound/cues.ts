/**
 * Which way a step's sound is played: how far up (`lift`, in degrees of the C major
 * scale: sampler.ts `liftSemitones`). The sounds themselves are the ladder's (ladder.ts), one per
 * step.
 *
 * - A run climbs the notes of C major one degree per right answer in a row, a full octave over
 *   eight: the glass tap from D5 through E5, F5, G5, A5, B5 and C6 to D6, a little louder each
 *   step (the tick's `climb`), and stays at D6 after that. A run mark's glint lands on the run's
 *   note, its second note a fourth above its first: 3 in a row lands on F5, 5 on A5, 8 on D6
 *   over a G major chord (the dominant, left open), so every milestone is the next step of the
 *   same climb, never a jump away and back. Round complete (ladder.ts, Glow) starts on D6, where
 *   a full run ends, and resolves up onto C.
 * - Never the same sound more than twice in a row: a third is a degree higher, except a miss,
 *   which goes a degree lower: a third miss in a row must never sound like progress (`varied`).
 *
 * Imports only types, so the offline render (e2e/reward-sound.spec.ts) loads it as it is.
 */
import type { Step } from '../ladder.ts'

/** A run mark's glint lands on the run's note: the glint's own landing note is the tick's (D5), lifted as far as the run's tick would be. */
export const MARK_LIFT: Readonly<Record<number, number>> = Object.freeze({ 3: 2, 5: 4, 8: 7 })
/** A tick climbs one degree per right answer in a row, up to this, so a whole run rises steadily and tops out at D6 (1.2 kHz). */
export const TICK_CLIMB = 7

/**
 * The harmony a run mark's glint gains under the note it lands on, in semitones below it: 3 in a
 * row is the plain notes, 5 adds the octave below (a fuller note), 8 a G major chord under its D6
 * (B5 and G5): the dominant, open, which round complete resolves to C. Each milestone is richer
 * than the last, not only higher.
 */
export const MARK_HARMONY: Readonly<Record<number, readonly number[]>> = Object.freeze({ 3: Object.freeze([]), 5: Object.freeze([-12]), 8: Object.freeze([-3, -7]) })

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
