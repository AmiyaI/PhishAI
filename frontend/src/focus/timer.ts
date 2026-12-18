/**
 * The focus timer's state machine: pure functions, with no clock, no storage and no React in them
 * (useFocusTimer.ts owns those). The timer belongs to its tab: nothing here is shared.
 *
 * Time is kept as what is left (`left`), moved on by `elapse`, which is told how much time has
 * passed. The hook works that out from two clocks (useFocusTimer.ts `passed`): the monotonic clock,
 * which a change of the wall clock cannot move, and the wall clock, which still counts a laptop's
 * sleep. A phase therefore never gains time without a press: a clock set back adds nothing, and one
 * set forward (or a sleep) ends the phase early, as time that passed does.
 *
 * Phases follow the classic order: focus, a short break, focus, ... and after `every` focus
 * blocks a long break. A focus phase that ends starts its break by itself (the break prompt is
 * passive: nothing opens, nothing is asked). A break that ends leaves the next focus phase
 * waiting for the learner's Start, which is also the press the browser needs before it lets a
 * page play a sound (useFocusSound.ts).
 *
 * The timer awards nothing: it holds no XP, score or streak.
 */

export type Phase = 'focus' | 'short' | 'long'
export const PHASES: readonly Phase[] = ['focus', 'short', 'long']

/** The lengths a learner may choose, in minutes, and where they start. */
export const LIMITS = {
  focus: { min: 5, max: 90, fallback: 25 },
  short: { min: 1, max: 30, fallback: 5 },
  long: { min: 5, max: 60, fallback: 15 },
  /** Focus blocks before a long break. */
  every: { min: 2, max: 8, fallback: 4 },
} as const

export type Lengths = { readonly [Key in keyof typeof LIMITS]: number }
export const DEFAULT_LENGTHS: Lengths = { focus: 25, short: 5, long: 15, every: 4 }
export const LENGTH_NAMES = ['focus', 'short', 'long', 'every'] as const

/** A length as a whole number within its limits; the default for anything that is not a number. */
export function clampLength(name: keyof Lengths, value: unknown): number {
  const { min, max, fallback } = LIMITS[name]
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  return Math.min(max, Math.max(min, Math.round(value)))
}

export type Timer = {
  /** Which phase this is since the timer was made: each has its own number, so its end is told once. */
  readonly seq: number
  readonly phase: Phase
  /** The focus block this phase belongs to, 1 to `every`: the current focus block, or the one a break follows. */
  readonly block: number
  /** The phase's length (ms), fixed when it began. */
  readonly total: number
  /** Milliseconds left in it. */
  readonly left: number
  readonly running: boolean
  /** This phase followed on by itself (the last one ran out), rather than from a press. */
  readonly auto: boolean
}

/** Waiting to be started, running, or paused part way. */
export type Status = 'ready' | 'running' | 'paused'

/** A phase that ended, and how long ago (ms), as of the moment the time was moved on to. */
export type Ended = { readonly phase: Phase; readonly ago: number }

const MINUTE = 60_000
/** The largest phase number a stored timer may hold: a larger one is read as no timer. */
export const MAX_SEQ = 1_000_000_000
/** The number of the phase after `seq`; it starts over at the limit, so a stored number never overflows into one that reads as no timer. */
function bump(seq: number): number {
  return seq >= MAX_SEQ ? 1 : seq + 1
}

/** The most phases that can end by themselves in one `elapse`: a focus phase and the break it starts, with room to spare. */
const ELAPSE_LIMIT = 4

export function phaseMs(phase: Phase, lengths: Lengths): number {
  return lengths[phase] * MINUTE
}

function begin(phase: Phase, block: number, seq: number, lengths: Lengths, auto: boolean): Timer {
  const total = phaseMs(phase, lengths)
  return { seq, phase, block, total, left: total, running: false, auto }
}

/** A fresh timer: the first focus block, waiting for Start. */
export function initialTimer(lengths: Lengths, seq = 1): Timer {
  return begin('focus', 1, seq, lengths, false)
}

export function statusOf(timer: Timer): Status {
  if (timer.running) return 'running'
  return timer.left < timer.total ? 'paused' : 'ready'
}

/** The phase after this one, and its focus block. */
function following(timer: Timer, lengths: Lengths): { phase: Phase; block: number } {
  if (timer.phase === 'focus') return { phase: timer.block >= lengths.every ? 'long' : 'short', block: Math.min(timer.block, lengths.every) }
  if (timer.phase === 'long') return { phase: 'focus', block: 1 }
  return { phase: 'focus', block: Math.min(timer.block + 1, lengths.every) }
}

/**
 * The timer after `ms` of time has passed: a running phase has that much less left; one that ran
 * out is passed through, in order. A focus phase that ended starts its break at the moment it ended
 * (so a laptop that slept through both finds the break over, and the next focus phase waiting); a
 * break that ended leaves the next focus phase waiting. A paused or waiting timer does not move.
 * `ended` lists what passed, oldest first, each with how long ago it ended.
 */
export function elapse(timer: Timer, ms: number, lengths: Lengths): { timer: Timer; ended: Ended[] } {
  let current = timer
  let rest = Math.max(0, ms)
  const ended: Ended[] = []
  for (let pass = 0; pass < ELAPSE_LIMIT; pass++) {
    if (!current.running) break
    if (rest < current.left) {
      current = { ...current, left: current.left - rest }
      break
    }
    rest -= current.left
    ended.push({ phase: current.phase, ago: rest })
    const next = following(current, lengths)
    const started = begin(next.phase, next.block, bump(current.seq), lengths, true)
    // A focus phase hands over to its break; a break leaves the next focus phase for the learner to start.
    current = current.phase === 'focus' ? { ...started, running: true } : started
  }
  return { timer: current, ended }
}

export function start(timer: Timer): Timer {
  return timer.running ? timer : { ...timer, running: true }
}

export function pause(timer: Timer): Timer {
  return timer.running ? { ...timer, running: false } : timer
}

/** Moves on to the next phase, waiting to be started (a skipped focus phase leads to its break, ready). */
export function skip(timer: Timer, lengths: Lengths): Timer {
  const next = following(timer, lengths)
  return begin(next.phase, next.block, bump(timer.seq), lengths, false)
}

/** Back to the first focus block, waiting to be started. */
export function reset(timer: Timer, lengths: Lengths): Timer {
  return initialTimer(lengths, bump(timer.seq))
}

/** New lengths reach the next phase; the phase that is running or paused keeps the length it began with, and one still waiting takes the new one. */
export function withLengths(timer: Timer, lengths: Lengths): Timer {
  if (statusOf(timer) !== 'ready') return timer
  const total = phaseMs(timer.phase, lengths)
  return total === timer.total ? timer : { ...timer, total, left: total }
}

/** "24:12": what is left, rounded up to the second so zero shows only when it is over. */
export function formatClock(ms: number): string {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  const minutes = Math.floor(seconds / 60)
  return `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

export const PHASE_NAME: Readonly<Record<Phase, string>> = { focus: 'Focus', short: 'Short break', long: 'Long break' }

/** A stored value as a timer, or null when it is not one (tampered, from another version, cut short): the timer then starts afresh. */
export function parseTimer(raw: unknown): Timer | null {
  if (typeof raw !== 'object' || raw === null) return null
  const { seq, phase, block, total, left, running, auto } = raw as Record<string, unknown>
  if (!PHASES.includes(phase as Phase)) return null
  if (typeof seq !== 'number' || !Number.isSafeInteger(seq) || seq < 1 || seq > MAX_SEQ) return null
  if (typeof block !== 'number' || !Number.isInteger(block) || block < 1 || block > LIMITS.every.max) return null
  const longest = Math.max(LIMITS.focus.max, LIMITS.short.max, LIMITS.long.max) * MINUTE
  if (typeof total !== 'number' || !Number.isFinite(total) || total < MINUTE || total > longest) return null
  if (typeof left !== 'number' || !Number.isFinite(left) || left < 0 || left > total) return null
  if (typeof running !== 'boolean' || typeof auto !== 'boolean') return null
  return { seq, phase: phase as Phase, block, total, left, running, auto }
}
