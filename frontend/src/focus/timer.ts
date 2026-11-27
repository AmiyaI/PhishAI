/**
 * The focus timer's state machine: pure functions of a stored state and the clock, with no
 * timers, no storage and no React in them (useFocusTimer.ts owns those).
 *
 * Timekeeping is by timestamps, never by counting ticks. A running phase stores the moment it
 * ends (`endsAt`, epoch milliseconds); what is left is that moment minus the clock now. So a
 * background tab whose timers are throttled, a laptop that slept, and a reload all find the
 * same answer, and nothing drifts. A paused or waiting phase stores what is left (`left`).
 *
 * Phases follow the classic order: focus, a short break, focus, ... and after `every` focus
 * blocks a long break. A focus phase that ends starts its break by itself (the break prompt is
 * passive: nothing opens, nothing is asked). A break that ends leaves the next focus phase
 * waiting for the learner's Start, which is also the press the browser needs before it lets a
 * page play a sound (focusSound.ts).
 *
 * The state is derived, never counted: nothing here adds up completed phases, so two tabs, or a
 * tab that was away for hours, cannot disagree or count twice (`settle` gives the same answer
 * in every tab from the same state). The timer awards nothing: it holds no XP, score or streak.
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

/** A length as a whole number within its limits; the default for anything that is not a number. */
export function clampLength(name: keyof Lengths, value: unknown): number {
  const { min, max, fallback } = LIMITS[name]
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback
  return Math.min(max, Math.max(min, Math.round(value)))
}

export function clampLengths(input: Partial<Record<keyof Lengths, unknown>>): Lengths {
  return { focus: clampLength('focus', input.focus), short: clampLength('short', input.short), long: clampLength('long', input.long), every: clampLength('every', input.every) }
}

export type Timer = {
  /** Which phase this is since the timer was first made: each phase has its own, so its end is said once. It only ever rises. */
  readonly seq: number
  /** Counts the changes made within one phase (a press, a moved end time). With `seq` it orders every state of the timer: see `newer`. */
  readonly rev: number
  /** When this phase began (epoch ms): the moment the last one ended for a phase that followed on by itself, else the press. */
  readonly since: number
  /** This phase followed on by itself (the last one ran out), rather than from a press: it is then told to the learner, and rung if it was just now. */
  readonly auto: boolean
  readonly phase: Phase
  /** The focus block this phase belongs to, 1 to `every`: the current focus block, or the one a break follows. */
  readonly block: number
  /** The phase's length (ms), fixed when it began. */
  readonly total: number
  /** Milliseconds left while it is not running. */
  readonly left: number
  /** When it ends (epoch ms) while it is running, otherwise null. */
  readonly endsAt: number | null
}

/** Waiting to be started, running, or paused part way. */
export type Status = 'ready' | 'running' | 'paused'

/** A phase that ended, and when. */
export type Ended = { readonly phase: Phase; readonly at: number }

const MINUTE = 60_000

export function phaseMs(phase: Phase, lengths: Lengths): number {
  return lengths[phase] * MINUTE
}

function begin(phase: Phase, block: number, seq: number, lengths: Lengths, since: number, auto: boolean): Timer {
  const total = phaseMs(phase, lengths)
  return { seq, rev: 0, since, auto, phase, block, total, left: total, endsAt: null }
}

/** A fresh timer: the first focus block, waiting for Start. */
export function initialTimer(lengths: Lengths, seq = 1, since = 0): Timer {
  return begin('focus', 1, seq, lengths, since, false)
}

/**
 * Whether `a` is a later state of the timer than `b`. A timer only ever moves forward: a later
 * phase is later whatever the clock says, and within a phase a later change is. Whatever reads a
 * state (a tab, a storage event, a refresh) keeps the later of what it holds and what it finds, so
 * a clock set back, an old stored copy or a write that failed can never bring back a phase that
 * is over or undo a press.
 */
export function newer(a: Timer, b: Timer): boolean {
  return a.seq > b.seq || (a.seq === b.seq && a.rev > b.rev)
}

export function statusOf(timer: Timer): Status {
  if (timer.endsAt !== null) return 'running'
  return timer.left < timer.total ? 'paused' : 'ready'
}

/** Milliseconds left at `now`: never more than the phase's length (a clock set back cannot lengthen it), never below zero. */
export function remaining(timer: Timer, now: number): number {
  if (timer.endsAt === null) return timer.left
  return Math.min(timer.total, Math.max(0, timer.endsAt - now))
}

/** The phase after this one, and its focus block. */
function following(timer: Timer, lengths: Lengths): { phase: Phase; block: number } {
  if (timer.phase === 'focus') return { phase: timer.block >= lengths.every ? 'long' : 'short', block: Math.min(timer.block, lengths.every) }
  if (timer.phase === 'long') return { phase: 'focus', block: 1 }
  return { phase: 'focus', block: Math.min(timer.block + 1, lengths.every) }
}

/** Phases that can end by themselves in one settle: a focus phase and the break it starts, with room to spare. */
const SETTLE_LIMIT = 4

/**
 * The timer as it stands at `now`: every phase that ended since is passed through, in order. A
 * focus phase that ended starts its break at the moment it ended (so a laptop that slept through
 * both finds the break over, and the next focus phase waiting); a break that ended leaves the next
 * focus phase waiting. `ended` lists what passed, oldest first, with the moment each ended.
 *
 * A running phase that would end more than its own length from now means the clock was set back:
 * it then ends its own length from now, so it never stalls and is never longer than it was set.
 */
export function settle(timer: Timer, now: number, lengths: Lengths): { timer: Timer; ended: Ended[] } {
  let current = timer
  const ended: Ended[] = []
  for (let pass = 0; pass < SETTLE_LIMIT; pass++) {
    if (current.endsAt === null) break
    if (current.endsAt - now > current.total) {
      // A change within the phase, so it is later than the state it replaces and is kept.
      current = { ...current, rev: current.rev + 1, endsAt: now + current.total }
      break
    }
    if (now < current.endsAt) break
    const at = current.endsAt
    ended.push({ phase: current.phase, at })
    const next = following(current, lengths)
    // The next phase starts at the moment this one ended, with the same revision: every tab derives the very same state.
    const started = { ...begin(next.phase, next.block, current.seq + 1, lengths, at, true), rev: current.rev }
    // A focus phase hands over to its break; a break leaves the next focus phase for the learner to start.
    current = current.phase === 'focus' ? { ...started, endsAt: at + started.total } : started
  }
  return { timer: current, ended }
}

/**
 * The end of a running phase moved by `by` ms: what a page does when it sees its own clock read
 * earlier than it did a moment ago (the clock was set back by `-by`). What is left then stays what
 * it was, so time left never grows without a press. After a reload nothing remembers what the
 * clock read before, and `settle` only holds the phase to its own length.
 */
export function shiftEnd(timer: Timer, by: number): Timer {
  if (timer.endsAt === null || by === 0) return timer
  return { ...timer, rev: timer.rev + 1, endsAt: timer.endsAt + by }
}

export function start(timer: Timer, now: number): Timer {
  if (timer.endsAt !== null) return timer
  return { ...timer, rev: timer.rev + 1, endsAt: now + timer.left }
}

export function pause(timer: Timer, now: number): Timer {
  if (timer.endsAt === null) return timer
  return { ...timer, rev: timer.rev + 1, left: remaining(timer, now), endsAt: null }
}

/** Moves on to the next phase, waiting to be started (a skipped focus phase leads to its break, ready). */
export function skip(timer: Timer, lengths: Lengths, now: number): Timer {
  const next = following(timer, lengths)
  return begin(next.phase, next.block, timer.seq + 1, lengths, now, false)
}

/** Back to the first focus block, waiting to be started. */
export function reset(timer: Timer, lengths: Lengths, now: number): Timer {
  return initialTimer(lengths, timer.seq + 1, now)
}

/** New lengths reach the next phase; the phase that is running or paused keeps the length it began with, and one still waiting takes the new one. */
export function withLengths(timer: Timer, lengths: Lengths): Timer {
  if (statusOf(timer) !== 'ready') return timer
  const total = phaseMs(timer.phase, lengths)
  if (total === timer.total) return timer
  return { ...timer, rev: timer.rev + 1, total, left: total }
}

/** "24:12": what is left, rounded up to the second so zero shows only when it is over. */
export function formatClock(ms: number): string {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  const minutes = Math.floor(seconds / 60)
  return `${String(minutes).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`
}

/** What is left in words for a screen reader: whole minutes, rounded up so it never says less than there is. */
export function spokenLeft(ms: number): string {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  if (seconds < 60) return 'less than a minute left'
  const minutes = Math.ceil(seconds / 60)
  return `${String(minutes)} ${minutes === 1 ? 'minute' : 'minutes'} left`
}

export const PHASE_NAME: Readonly<Record<Phase, string>> = { focus: 'Focus', short: 'Short break', long: 'Long break' }

/** A stored value as a timer, or null when it is not one (tampered, from another version, cut short): the timer then starts afresh. */
export function parseTimer(raw: unknown): Timer | null {
  if (typeof raw !== 'object' || raw === null) return null
  const { seq, rev, since, auto, phase, block, total, left, endsAt } = raw as Record<string, unknown>
  if (!PHASES.includes(phase as Phase)) return null
  if (typeof rev !== 'number' || !Number.isSafeInteger(rev) || rev < 0) return null
  if (typeof since !== 'number' || !Number.isFinite(since) || since < 0) return null
  if (typeof auto !== 'boolean') return null
  if (typeof seq !== 'number' || !Number.isSafeInteger(seq) || seq < 1) return null
  if (typeof block !== 'number' || !Number.isInteger(block) || block < 1 || block > LIMITS.every.max) return null
  const longest = Math.max(LIMITS.focus.max, LIMITS.short.max, LIMITS.long.max) * MINUTE
  if (typeof total !== 'number' || !Number.isFinite(total) || total < MINUTE || total > longest) return null
  if (typeof left !== 'number' || !Number.isFinite(left) || left < 0 || left > total) return null
  if (endsAt !== null && (typeof endsAt !== 'number' || !Number.isFinite(endsAt) || endsAt <= 0)) return null
  return { seq, rev, since, auto, phase: phase as Phase, block, total, left, endsAt }
}
