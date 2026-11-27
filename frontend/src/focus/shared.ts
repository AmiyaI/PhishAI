/**
 * Everything the focus timer shares between a learner's tabs is ONE stored value, `Shared`, and
 * every change to it is a pure function of the value as it stands: a transition (`settleShared`,
 * `pressShared`, `lengthsShared`, `ownerShared`). store.ts runs each transition inside one Web Lock
 * (read the stored value, apply the function, write the result), so no two transitions ever
 * interleave and nothing needs to be guessed about another tab. localStorage alone cannot do that:
 * it has no atomic read, change and write.
 *
 * What lives in it, and why it is one value rather than several keys:
 *
 * - `timer`: the phase, as timer.ts holds it.
 * - `lengths`: the chosen lengths. Changing them is a transition like a press, so a press always
 *   sees the lengths another tab just set.
 * - `seen`: the last wall clock reading a tab settled the timer with. A clock set back shows as a
 *   reading earlier than `seen`; the first tab to see it holds the phase back inside the lock and
 *   moves `seen` to its own reading, so a tab that comes after finds nothing left to correct. It is
 *   brought up to date at most every SEEN_STALE_MS, so a set back of less than that is not noticed.
 * - `chimed`: the last phase whose end was rung. The tab whose transition ends a phase, and finds it
 *   not yet rung, rings it: the claim is a field set in the same critical section, not a token.
 * - `owner`: the tab the sound may come from (the one pressed in last).
 * - `rev`: counts every write, so a page can tell which of two copies is later (a copy this page
 *   holds because storage refused it, and the older one in storage).
 */
import {
  MAX_COUNT,
  clampLengths,
  holdBack,
  initialTimer,
  parseTimer,
  settle,
  withLengths,
  DEFAULT_LENGTHS,
  type Ended,
  type Lengths,
  type Timer,
} from './timer.ts'

export type Shared = {
  readonly rev: number
  readonly timer: Timer
  readonly lengths: Lengths
  readonly seen: number
  readonly chimed: number
  readonly owner: string | null
}

/** A phase that ended longer ago than this (a laptop that woke up, a tab that was throttled) is told, not rung. */
export const CHIME_WINDOW_MS = 15_000
/** How stale `seen` may get before a transition renews it (ms): a clock set back by less is not noticed. */
export const SEEN_STALE_MS = 5000

export function freshShared(now: number, lengths: Lengths = DEFAULT_LENGTHS): Shared {
  return { rev: 0, timer: initialTimer(lengths, 1, now), lengths, seen: now, chimed: 0, owner: null }
}

/** A stored value as a Shared, or null when it is not one, or holds a counter that cannot be advanced safely: it is then treated as absent. */
export function parseShared(raw: unknown): Shared | null {
  if (typeof raw !== 'object' || raw === null) return null
  const { rev, timer, lengths, seen, chimed, owner } = raw as Record<string, unknown>
  if (typeof rev !== 'number' || !Number.isSafeInteger(rev) || rev < 0 || rev > MAX_COUNT) return null
  const parsed = parseTimer(timer)
  if (!parsed) return null
  if (typeof lengths !== 'object' || lengths === null) return null
  if (typeof seen !== 'number' || !Number.isFinite(seen) || seen < 0) return null
  if (typeof chimed !== 'number' || !Number.isSafeInteger(chimed) || chimed < 0 || chimed > MAX_COUNT) return null
  if (owner !== null && typeof owner !== 'string') return null
  return { rev, timer: parsed, lengths: clampLengths(lengths), seen, chimed, owner }
}

/** What a transition returns: the new value (the same object when nothing changed), and what it found. */
export type Outcome = {
  readonly state: Shared
  /** The timer after the phases that ran out were settled, before a press changed it. */
  readonly settled: Timer
  readonly ended: readonly Ended[]
  /** This transition ended a phase just now that no tab had rung yet: its tab rings it. */
  readonly rang: boolean
}

/** The value at the clock `now`: a clock set back held against, phases that ran out settled, a just ended phase claimed for its chime. */
export function settleShared(state: Shared, now: number): Outcome {
  const back = state.seen - now
  const held = back > 0 ? holdBack(state.timer, back) : state.timer
  const seen = back > 0 || now - state.seen >= SEEN_STALE_MS ? now : state.seen
  const { timer, ended } = settle(held, now, state.lengths)
  const last = ended.at(-1)
  const rang = last !== undefined && now - last.at <= CHIME_WINDOW_MS && timer.seq > state.chimed
  const chimed = rang ? timer.seq : state.chimed
  const changed = timer !== state.timer || seen !== state.seen || chimed !== state.chimed
  return { state: changed ? { ...state, timer, seen, chimed } : state, settled: timer, ended, rang }
}

/** A press: the value settled at `now`, then `change` applied to the timer, and this tab made the owner of the sound. */
export function pressShared(state: Shared, now: number, tab: string, change: (timer: Timer, now: number, lengths: Lengths) => Timer): Outcome {
  const base = settleShared(state, now)
  const timer = change(base.state.timer, now, base.state.lengths)
  const owner = tab
  const changed = timer !== base.state.timer || owner !== base.state.owner
  return { ...base, state: changed ? { ...base.state, timer, owner } : base.state }
}

/** New lengths: settled first, so a break that began by itself keeps its length; the new ones reach a phase still waiting and every one to come. */
export function lengthsShared(state: Shared, now: number, tab: string, lengths: Lengths): Outcome {
  const base = settleShared(state, now)
  const clamped = clampLengths(lengths)
  const timer = withLengths(base.state.timer, clamped)
  return { ...base, state: { ...base.state, timer, lengths: clamped, owner: tab } }
}

/** This tab takes the sound. */
export function ownerShared(state: Shared, tab: string): Shared {
  return state.owner === tab ? state : { ...state, owner: tab }
}

/** Counters that would pass MAX_COUNT: the timer starts afresh instead (nothing is ever written that reads back as absent). */
export function bounded(state: Shared, now: number): Shared {
  if (state.rev < MAX_COUNT && state.timer.seq < MAX_COUNT && state.chimed < MAX_COUNT) return state
  return { ...freshShared(now, state.lengths), owner: state.owner }
}

/** The later of two copies of the value (a tie goes to `stored`, which is what the last write left). */
export function later(stored: Shared | null, held: Shared | null): Shared | null {
  if (stored === null) return held
  if (held === null) return stored
  return held.rev > stored.rev ? held : stored
}
