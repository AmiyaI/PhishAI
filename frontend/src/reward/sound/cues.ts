/**
 * Which way a step's sound is played: how far up the scale (`lift`, in degrees of synth.ts's
 * pentatonic scale). The sounds themselves are the ladder's (ladder.ts), one per step.
 *
 * - In a row, each step one note higher. The run marks' glints climb: 3 in a row ends on F♯6,
 *   5 on G♯6, 8 on B6 (the proposal's notes). A tick climbs with the run as well, from F♯5 to
 *   E6 over eight right answers (F♯5, G♯5, B5, C♯6, E6 on the ticks between the marks), so a run
 *   is heard building, steadily, without turning shrill.
 * - Never the same sound more than twice in a row: a third would be one degree higher (`varied`).
 *
 * Imports only types, so the offline render (e2e/reward-sound.spec.ts) loads it as it is.
 */
import type { Step } from '../ladder.ts'

/** The glint of a run mark climbs one degree per mark. */
export const MARK_LIFT: Readonly<Record<number, number>> = Object.freeze({ 3: 1, 5: 2, 8: 3 })
/** A tick climbs two degrees for every three right answers in a row, up to this, so a whole run rises steadily and stays under 1.4 kHz. */
export const TICK_CLIMB = 4

/** How far up its step's sound an answer's moment plays. */
export function answerLift(moment: { step: Step; run: number; mark: number | null }): number {
  if (moment.step === 'glint') return moment.mark === null ? 0 : (MARK_LIFT[moment.mark] ?? 0)
  if (moment.step === 'tick') return Math.min(Math.round((Math.max(moment.run, 1) - 1) * (2 / 3)), TICK_CLIMB)
  return 0
}

/** The key of a sound as heard: its step and its lift. */
export function soundKey(step: Step, lift: number): string {
  return `${step}:${String(lift)}`
}

/** `lift`, raised a degree at a time until the sound is not the same as both of the last two heard. */
export function varied(recent: readonly string[], step: Step, lift: number): number {
  let value = lift
  while (recent.length >= 2 && recent.at(-1) === soundKey(step, value) && recent.at(-2) === soundKey(step, value)) value += 1
  return value
}
