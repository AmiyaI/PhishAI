import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { onLearnerStorageCleanup } from '../reward/sound/soundStore.ts'
import { focusKeys, readLengths, readSnapshot, tabStorage, writeLength, writeSnapshot } from './storage.ts'
import {
  LENGTH_NAMES,
  PHASE_NAME,
  clampLength,
  elapse,
  initialTimer,
  pause,
  reset,
  skip,
  start,
  statusOf,
  withLengths,
  type Ended,
  type Lengths,
  type Status,
  type Timer,
} from './timer.ts'

/** A phase that ended longer ago than this (a throttled tab, a laptop that woke up) is told, not rung. */
export const CHIME_WINDOW_MS = 15_000
/** Makes a repeat of the region's words a change, so a screen reader reads them again. */
const NO_BREAK_SPACE = ' '

/** The two clocks time is read from: tests replace them. */
export type Clocks = { mono: () => number; wall: () => number }
export const browserClocks: Clocks = { mono: () => performance.now(), wall: () => Date.now() }

type Options = { clocks?: Clocks; storage?: Parameters<typeof readSnapshot>[1] & Parameters<typeof writeSnapshot>[2] }

export type FocusTimer = {
  timer: Timer
  status: Status
  /** Milliseconds left in the phase as of the last tick. */
  left: number
  lengths: Lengths
  /** False while this browser refuses to keep the timer across a reload (it still runs). */
  timerSaved: boolean
  /** False while a length could not be saved: it holds in this tab only, and is tried again with the next change. */
  lengthsSaved: boolean
  /** What the polite live region says: a phase change, or what a press did. */
  said: string
  startTimer: () => void
  pauseTimer: () => void
  skipPhase: () => void
  resetTimer: () => void
  setLengths: (next: Lengths) => void
}

function minutes(ms: number): string {
  const value = Math.round(ms / 60_000)
  return `${String(value)} ${value === 1 ? 'minute' : 'minutes'}`
}

/** What a learner hears when a phase follows on by itself, naming only the phase now current and its own length. */
function handoverText(timer: Timer): string {
  if (timer.phase === 'focus') return `Break over. Focus is ready, ${minutes(timer.total)}. Press Start when you are.`
  const prior = timer.phase === 'long' ? 'Focus block done.' : 'Focus done.'
  return `${prior} ${PHASE_NAME[timer.phase]} started, ${minutes(timer.total)}.`
}

/**
 * The focus timer of this tab. It belongs to the tab: the state is in memory, mirrored to this
 * tab's sessionStorage (so a reload finds its place), and nothing is shared with another tab. A
 * press applies at once and in this call, and there is nothing to wait on.
 *
 * Time is moved on by what has passed since the last look, taken from two clocks: the monotonic
 * clock (performance.now), which a change of the wall clock cannot move, and the wall clock, which
 * keeps counting while a laptop sleeps and the monotonic clock may not. The larger of the two
 * passed, and never less than nothing: so a throttled background tab and a sleep find the right
 * time, a wall clock set back adds nothing, and one set forward (indistinguishable from a sleep)
 * ends the phase early. What is left never grows without a press.
 *
 * After a reload only the wall clock is left to go by: the timer is found again as it was when last
 * changed, less the wall clock time since. THE ONE LIMIT: a wall clock changed while the page was
 * closed shifts the phase by that amount (a clock set back counts as no time having passed).
 *
 * The lengths are preferences, shared between tabs as plain values (storage.ts): read when a phase
 * begins or a press needs them, each written alone. A length that could not be saved holds in this
 * tab, and is written again with the next change.
 */
export function useFocusTimer(owner: string, chime: () => void, options: Options = {}): FocusTimer {
  const keys = useMemo(() => focusKeys(owner), [owner])
  const clocks = options.clocks ?? browserClocks
  const storage = options.storage ?? tabStorage()
  const [initial] = useState(() => {
    const lengths = readLengths(keys)
    const snapshot = readSnapshot(keys, storage)
    const at = { mono: clocks.mono(), wall: clocks.wall() }
    return { at, lengths, timer: snapshot ? elapse(snapshot.timer, at.wall - snapshot.savedAt, lengths).timer : initialTimer(lengths) }
  })
  const [timer, setTimer] = useState(initial.timer)
  const [lengths, setLengthsState] = useState(initial.lengths)
  const [timerSaved, setTimerSaved] = useState(true)
  const [lengthsSaved, setLengthsSaved] = useState(true)
  const [said, setSaid] = useState('')
  /** The timer as it is now, for the handlers that run later than the render that made them. */
  const latest = useRef(initial.timer)
  /** What the clocks read at the last look. */
  const last = useRef(initial.at)
  /** The newest phase this tab has told. */
  const dealt = useRef(initial.timer.seq)
  /** Lengths this page chose and storage refused: they hold here until written. */
  const pending = useRef(new Map<keyof Lengths, number>())
  /** Cleared when the learner goes (unmount, signing out, another account): nothing is written for them after. */
  const alive = useRef(true)
  const chimeNow = useRef(chime)
  useEffect(() => {
    chimeNow.current = chime
  }, [chime])
  useEffect(() => {
    alive.current = true
    const off = onLearnerStorageCleanup((kept) => {
      if (kept !== owner) alive.current = false
    })
    return () => {
      off()
      alive.current = false
    }
  }, [owner])

  const say = useCallback((text: string) => {
    setSaid((previous) => (previous === text ? `${text}${NO_BREAK_SPACE}` : text))
  }, [])

  /** The lengths now: what storage holds (another tab may have changed them), with this page's own unsaved choices over it. */
  const currentLengths = useCallback((): Lengths => {
    const stored = readLengths(keys)
    const own = pending.current
    return { focus: own.get('focus') ?? stored.focus, short: own.get('short') ?? stored.short, long: own.get('long') ?? stored.long, every: own.get('every') ?? stored.every }
  }, [keys])

  const commit = useCallback((next: Timer) => {
    latest.current = next
    setTimer(next)
  }, [])

  const persist = useCallback(
    (next: Timer) => {
      if (!alive.current) return
      setTimerSaved(writeSnapshot(keys, { timer: next, savedAt: clocks.wall() }, storage))
    },
    [clocks, keys, storage],
  )

  /** Tells a phase that followed on by itself, once: in words, and with a chime if it ended just now. */
  const observe = useCallback(
    (next: Timer, ended: Ended | undefined) => {
      if (next.seq === dealt.current) return
      dealt.current = next.seq
      if (!next.auto || ended === undefined) return
      say(handoverText(next))
      if (ended.ago <= CHIME_WINDOW_MS) chimeNow.current()
    },
    [say],
  )

  /** Moves the timer on by what has passed (the larger of the two clocks' time, never less than none), and tells what ran out. */
  const advance = useCallback((): Timer => {
    const mono = clocks.mono()
    const wall = clocks.wall()
    const passed = Math.max(0, mono - last.current.mono, wall - last.current.wall)
    last.current = { mono, wall }
    const now = currentLengths()
    const { timer: next, ended } = elapse(latest.current, passed, now)
    commit(next)
    setLengthsState((current) => (LENGTH_NAMES.every((name) => current[name] === now[name]) ? current : now))
    if (ended.length > 0) {
      observe(next, ended.at(-1))
      persist(next)
    }
    return next
  }, [clocks, commit, currentLengths, observe, persist])

  /** A press: the time is moved on first (a boundary just crossed is told), then the change is applied, here and now. */
  const act = useCallback(
    (change: (timer: Timer, lengths: Lengths) => Timer, words?: (next: Timer) => string) => {
      const base = advance()
      const next = change(base, currentLengths())
      dealt.current = next.seq
      commit(next)
      persist(next)
      if (words) say(words(next))
    },
    [advance, commit, currentLengths, persist, say],
  )

  // Followed in step: the next whole second while it runs; at once when this tab is shown again.
  const running = timer.running
  useEffect(() => {
    if (!running) return
    const id = window.setTimeout(advance, (timer.left % 1000 || 1000) + 15)
    return () => {
      window.clearTimeout(id)
    }
  }, [running, timer, advance])

  useEffect(() => {
    const returned = () => {
      if (document.visibilityState !== 'hidden') advance()
    }
    window.addEventListener('pageshow', returned)
    window.addEventListener('focus', returned)
    document.addEventListener('visibilitychange', returned)
    return () => {
      window.removeEventListener('pageshow', returned)
      window.removeEventListener('focus', returned)
      document.removeEventListener('visibilitychange', returned)
    }
  }, [advance])

  const startTimer = useCallback(() => {
    act((current) => start(current))
  }, [act])
  const pauseTimer = useCallback(() => {
    act((current) => pause(current))
  }, [act])
  const skipPhase = useCallback(() => {
    act(
      (current, now) => skip(current, now),
      (next) => `${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const resetTimer = useCallback(() => {
    act(
      (current, now) => reset(current, now),
      (next) => `Timer reset. ${PHASE_NAME[next.phase]} is ready, ${minutes(next.total)}.`,
    )
  }, [act])
  const setLengths = useCallback(
    (next: Lengths) => {
      const before = currentLengths()
      // Each length that changed is written alone, together with any this page could not write before.
      for (const name of LENGTH_NAMES) {
        const value = clampLength(name, next[name])
        if (value === before[name] && !pending.current.has(name)) continue
        if (writeLength(keys, name, value)) pending.current.delete(name)
        else pending.current.set(name, value)
      }
      setLengthsSaved(pending.current.size === 0)
      setLengthsState(currentLengths())
      act((current, now) => withLengths(current, now))
    },
    [act, currentLengths, keys],
  )

  return { timer, status: statusOf(timer), left: timer.left, lengths, timerSaved, lengthsSaved, said, startTimer, pauseTimer, skipPhase, resetTimer, setLengths }
}
